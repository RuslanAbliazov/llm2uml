import re
from abc import ABC
from ast import literal_eval
from collections import defaultdict
from typing import Any, Dict, List, Literal, Optional, Set, Tuple, cast

from pydantic import BaseModel, ConfigDict

VISIBILITY_TYPES = Literal[
    "private", "protected", "package private", "package_private", "internal", "public"
]

NODE_TYPES = Literal["class", "variable", "function", "entity", "method", "field"]


def clean_id(data_id: str) -> str:
    return data_id.replace("()", "").replace(" ", "").strip()


class SubscriptableBaseModel(BaseModel):
    def __getitem__(self, key: Any) -> Any:
        return getattr(self, key)

    def __setitem__(self, key: Any, value: Any) -> None:
        return setattr(self, key, value)

    def get(self, key: Any, default: Any) -> Any:
        return getattr(self, key) if hasattr(self, key) else default

    def __str__(self):
        return str(self.model_dump(mode="json"))


class Node(SubscriptableBaseModel):
    type: NODE_TYPES
    name: str
    node_id: str
    description: Optional[str]
    visibility: VISIBILITY_TYPES
    return_type: Optional[str] = None
    params: Optional[str] = None
    source_class_id: Optional[str] = None


class Edge(SubscriptableBaseModel):
    node_id_from: str
    node_id_to: str
    description: Optional[str] = None


class Package(SubscriptableBaseModel):
    package_id: str
    children: List[str]
    description: Optional[str] = None


class Graph(SubscriptableBaseModel):
    nodes: List[Node]
    edges: List[Edge]
    packages: List[Package]


class GraphTemplate(ABC):
    def node_to_str(
        self,
        node: Node,
        methods: List[Node],
        fields: List[Node],
        hide_empty_members: bool,
    ) -> Optional[str]:
        if node.type in ("class", "entity"):
            fields_repr = [
                self.variable_template(
                    name=f.name, visibility=f.visibility, field_type=f.return_type
                )
                for f in fields
            ]
            methods_repr = [
                self.function_template(
                    name=m.name,
                    visibility=m.visibility,
                    return_type=m.return_type,
                    params=m.params,
                    description=m.description,
                )
                for m in methods
            ]
        elif node.type in ("function", "method"):
            fields_repr = []
            methods_repr = [
                self.function_template(
                    name=node.name,
                    visibility=node.visibility,
                    return_type=node.return_type,
                    params=node.params,
                    description=node.description,
                )
            ]
        elif node.type in ("variable", "field"):
            fields_repr = [
                self.variable_template(
                    name=node.name,
                    visibility=node.visibility,
                    field_type=node.return_type,
                )
            ]
            methods_repr = []
        else:
            return None

        return self.node_template(
            name=node.name,
            node_id=node.node_id,
            hide_empty_members=hide_empty_members,
            node_type=node.type,
            description=node.description,
            fields=fields_repr,
            methods=methods_repr,
        )

    def node_template(self, name, node_id, hide_empty_members, node_type, description, fields, methods):
        raise NotImplementedError()

    def edge_template(self, node_id_from, node_id_to, description=None):
        raise NotImplementedError()

    def package_template(self, package_id, content):
        raise NotImplementedError()

    def function_template(self, name, visibility, return_type, params, description):
        raise NotImplementedError()

    def variable_template(self, name, visibility, field_type):
        raise NotImplementedError()

    def diagram_template(self, content, hide_empty_members):
        raise NotImplementedError()


class MermaidJSFlowchartTemplate(GraphTemplate):
    def __init__(self, enable_links: bool = False):
        self.VISIBILITY_MAP = {
            "private": "-", "protected": "#",
            "package private": "~", "package_private": "~",
            "internal": "~", "public": "+",
        }
        self.NODE_TYPE_MAP = {
            "class": "baseClass", "variable": "variable",
            "function": "function", "entity": "entity",
            "method": "method", "field": "field",
        }
        self.enable_links = enable_links
        self.links = []

    def node_template(self, name, node_id, hide_empty_members, node_type, description, fields, methods):
        template = [f'{node_id}["']
        node_content = [f"{name}"]
        if description and len(description) > 0:
            node_content.append(f"{description}")
        if len(fields) > 0:
            node_content += fields
        if len(methods) > 0:
            node_content += methods
        template.append('<hr color="black"/>'.join(node_content))
        template.append(f'"]:::{self.NODE_TYPE_MAP[node_type]}')
        if self.enable_links:
            self.links.append(
                f"click {node_id} href \"javascript:markNode('{node_id}')\""
            )
        return "\n".join(template)

    def edge_template(self, node_id_from, node_id_to, description=None):
        if description is None or len(description) == 0:
            return f"{node_id_from} --> {node_id_to}"
        return f'{node_id_from} -- "{description}" --> {node_id_to}'

    def package_template(self, package_id, content):
        return "\n".join([f"subgraph {package_id}", *content.split("\n"), "end"])

    def function_template(self, name, visibility, return_type, params, description):
        return f"{self.VISIBILITY_MAP[visibility]}{name}({params}) {return_type}"

    def variable_template(self, name, visibility, field_type):
        assert field_type is not None
        return f"{self.VISIBILITY_MAP[visibility]}{name} {field_type}"

    def diagram_template(self, content, hide_empty_members):
        return "\n".join([
            "flowchart TB",
            *content.split("\n"),
            "classDef baseClass fill:lightgreen",
            "classDef variable fill:PaleTurquoise",
            "classDef function fill:PapayaWhip",
            "classDef entity fill:Thistle",
            "classDef method fill:Coral",
            "classDef field fill:lightblue",
        ])


class PlantUMLTemplate(GraphTemplate):
    def __init__(self):
        self.VISIBILITY_MAP = {
            "private": "-", "protected": "#",
            "package private": "~", "package_private": "~",
            "internal": "~", "public": "+",
        }
        self.NODE_TYPE_MAP = {
            "class": "", "variable": "<< (V,cyan) >>",
            "function": "<< (F,orange) >>", "entity": "<< (E,orchid) >>",
            "method": "<< (M,tomato) >>", "field": "<< (f,lightblue) >>",
        }

    def node_template(self, name, node_id, hide_empty_members, node_type, description, fields, methods):
        if name == node_id:
            template = [f"class {name} {self.NODE_TYPE_MAP[node_type]}" + "{"]
        else:
            template = [f'class "{name}" as {node_id} {self.NODE_TYPE_MAP[node_type]}' + "{"]
        if description and len(description) > 0:
            template.append(f"{description}")
        if not hide_empty_members or len(fields) > 0 or len(methods) > 0:
            template.append("--")
        if len(fields) > 0:
            template += fields
        if len(methods) > 0:
            template += methods
        template.append("}")
        return "\n".join(template)

    def edge_template(self, node_id_from, node_id_to, description=None):
        if description is None or len(description) == 0:
            return f'"{node_id_from}" --> "{node_id_to}"'
        return f'"{node_id_from}" --> "{node_id_to}" : "{description}"'

    def package_template(self, package_id, content):
        return f"package {package_id}" + " {\n" + content + "\n}"

    def function_template(self, name, visibility, return_type, params, description):
        return f"{self.VISIBILITY_MAP[visibility]}{name}({params}) : {return_type}"

    def variable_template(self, name, visibility, field_type):
        assert field_type is not None
        return f"{self.VISIBILITY_MAP[visibility]}{field_type} {name}"

    def diagram_template(self, content, hide_empty_members):
        return "\n".join([
            "@startuml", "set separator none",
            *(["hide empty members"] if hide_empty_members else []),
            content, "@enduml",
        ])


def generate_nodes_repr(nodes, classes, nodes_to_show, hide_empty_members, graph_template):
    nodes_repr = {}
    for node in nodes:
        if node.node_id in nodes_to_show:
            methods = classes.get(node.node_id, {}).get("methods", [])
            fields = classes.get(node.node_id, {}).get("fields", [])
            cur_repr = graph_template.node_to_str(node, methods, fields, hide_empty_members)
            if cur_repr is not None:
                nodes_repr[node.node_id] = cur_repr
    return nodes_repr


def generate_edges_repr(graph, nodes_to_show, graph_template):
    edges_repr = [
        graph_template.edge_template(
            node_id_from=node_id_from, node_id_to=node_id_to, description=description
        )
        for node_id_from, children in graph.items()
        if node_id_from in nodes_to_show
        for node_id_to, description in children.items()
        if node_id_to in nodes_to_show
    ]
    return edges_repr


def generate_package_repr(package_graph, nodes_repr, graph_template):
    package_repr = {}
    visited = set()

    def dfs(package_id):
        if package_id in visited:
            return None
        visited.add(package_id)
        components_repr = []
        for component_id in package_graph[package_id]:
            if component_id in nodes_repr:
                components_repr.append(nodes_repr[component_id])
                del nodes_repr[component_id]
            elif component_id in package_graph:
                if component_id in package_repr:
                    components_repr.append(package_repr[component_id])
                    del package_repr[component_id]
                else:
                    cur_component_repr = dfs(component_id)
                    if cur_component_repr is not None:
                        components_repr.append(cur_component_repr)
        return graph_template.package_template(
            package_id=package_id, content="\n".join(components_repr)
        )

    for package_id in package_graph:
        if package_id not in visited:
            package_repr[package_id] = dfs(package_id)
    return package_repr


def process_graph(nodes, graph, package_graph, outside_members):
    classes = defaultdict(lambda: defaultdict(list))
    nodes_to_show = set()
    reversed_graph = defaultdict(list)

    for node_id_from, children in graph.items():
        for node_id_to in children:
            reversed_graph[node_id_to].append(node_id_from)

    node_to_package = {
        child_id: parent_id
        for parent_id, children in package_graph.items()
        for child_id in children
    }
    nodes_types = {node.node_id: node.type for node in nodes}

    for node in nodes:
        if node.type in ("method", "field"):
            source_class_id = node.source_class_id
            node_pkg = node_to_package.get(node.node_id, None)
            if (
                source_class_id is not None
                and source_class_id in nodes_types
                and nodes_types[source_class_id] == "class"
            ):
                if not outside_members:
                    classes[source_class_id][f"{node.type}s"].append(node)
                    if node_pkg is not None:
                        package_graph[node_pkg].discard(node.node_id)
                    continue
                else:
                    class_pkg = node_to_package.get(source_class_id, None)
                    if class_pkg is not None:
                        if node_pkg is None:
                            package_graph[class_pkg].add(node["node_id"])
                        else:
                            package_graph[class_pkg].add(node_pkg)
                            package_graph[node_pkg].discard(class_pkg)

        nodes_to_show.add(node.node_id)

    if not outside_members:
        for source_class_id, members_dict in classes.items():
            for member in members_dict["methods"] + members_dict["fields"]:
                graph[source_class_id].update(graph[member.node_id])
                graph[member.node_id] = dict()

    return classes, nodes_to_show


class GraphConvertConfig(SubscriptableBaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)
    outside_members: bool = True
    hide_empty_members: bool = True
    graph_template: GraphTemplate = PlantUMLTemplate()


def convert_graph(generated_graph, graph_convert_config):
    nodes = generated_graph.nodes
    edges = generated_graph.edges
    packages = generated_graph.packages

    package_graph = {p.package_id: set(p.children) for p in packages}
    graph = defaultdict(dict)
    for e in edges:
        graph[e.node_id_from][e.node_id_to] = e.description

    classes, nodes_to_show = process_graph(
        nodes=nodes, graph=graph, package_graph=package_graph,
        outside_members=graph_convert_config["outside_members"],
    )
    nodes_repr = generate_nodes_repr(
        nodes=nodes, classes=classes, nodes_to_show=nodes_to_show,
        hide_empty_members=graph_convert_config["hide_empty_members"],
        graph_template=graph_convert_config["graph_template"],
    )
    edges_repr = generate_edges_repr(
        graph=graph, nodes_to_show=nodes_to_show,
        graph_template=graph_convert_config["graph_template"],
    )
    package_repr = generate_package_repr(
        package_graph=package_graph, nodes_repr=nodes_repr,
        graph_template=graph_convert_config["graph_template"],
    )

    links = []
    if type(graph_convert_config.graph_template) is MermaidJSFlowchartTemplate:
        if graph_convert_config.graph_template.enable_links:
            links = graph_convert_config.graph_template.links

    result = graph_convert_config.graph_template.diagram_template(
        content="\n".join(
            [*nodes_repr.values(), *package_repr.values(), *edges_repr, *links]
        ),
        hide_empty_members=graph_convert_config["hide_empty_members"],
    )
    return result


def fix_format(generated_graph_dict):
    nodes_ids_map = {
        node["node_id"]: clean_id(node["node_id"])
        for node in generated_graph_dict["nodes"]
    }
    packages_ids_map = {
        package["package_id"]: clean_id(package["package_id"])
        for package in generated_graph_dict["packages"]
    }
    ids_map = packages_ids_map | nodes_ids_map

    generated_graph_dict["nodes"] = [
        node | {"node_id": nodes_ids_map[node["node_id"]]}
        for node in generated_graph_dict["nodes"]
    ]
    generated_graph_dict["edges"] = [
        edge | {
            "node_id_from": nodes_ids_map[edge["node_id_from"]],
            "node_id_to": nodes_ids_map[edge["node_id_to"]],
        }
        for edge in generated_graph_dict["edges"]
        if edge["node_id_from"] in nodes_ids_map and edge["node_id_to"] in nodes_ids_map
    ]
    generated_graph_dict["packages"] = [
        package | {
            "package_id": packages_ids_map[package["package_id"]],
            "children": [
                ids_map[node_id]
                for node_id in package["children"]
                if node_id in ids_map
            ],
        }
        for package in generated_graph_dict["packages"]
        if packages_ids_map[package["package_id"]] not in nodes_ids_map
    ]
    return generated_graph_dict


def convert_str_graph(generated_graph_str, graph_convert_config):
    generated_graph_str_clean = re.sub(
        r"(?<![a-zA-Z0-9_])null(?![a-zA-Z0-9_])", "None", generated_graph_str.strip()
    )
    generated_graph_dict = literal_eval(generated_graph_str_clean)
    generated_graph = Graph(**fix_format(generated_graph_dict))
    return convert_graph(generated_graph, graph_convert_config)


def parse_str_graph(generated_graph_str):
    """Parse a graph string and return structured data as a plain dict."""
    generated_graph_str_clean = re.sub(
        r"(?<![a-zA-Z0-9_])null(?![a-zA-Z0-9_])", "None", generated_graph_str.strip()
    )
    generated_graph_dict = literal_eval(generated_graph_str_clean)
    graph = Graph(**fix_format(generated_graph_dict))
    return graph.model_dump(mode="json")
