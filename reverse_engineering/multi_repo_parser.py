"""Multi-file Java project parser for UML relationship extraction.

Parses a Java repository (any number of files, any number of packages) using
the `javalang` pure-Python parser. No compilation or build step required.

What is extracted
-----------------
- Classes and interfaces with their package, visibility, fields, methods,
  and constructors (including nested / inner classes with correct FQNs).
- **Inheritance**: `extends` and `implements`.
- **Associations**: fields whose declared type is a project class.
- **Dependencies** (semantic use relationships):
  - Method parameter types.
  - Method return types.
  - Constructor parameter types.
  - Local variable types in method bodies.
  - All of the above for *generic type arguments*
    (e.g. ``List<Person>``, ``Map<K, List<V>>``).

Type resolution
---------------
All simple type names are resolved to fully-qualified class names (FQCNs)
using the project-wide class index, import declarations, and enclosing-class
chain lookup. Unknown types (JDK, third-party libraries) are left as-is.

Limitations
-----------
- Dependencies arising from static method calls on utility classes are not
  extracted (e.g. ``Utils.format(...)`` does not produce a dependency on
  ``Utils``).
- Enum types are not treated as classes and do not produce relationships.

Typical usage
-------------
>>> from multi_repo_parser import parse_repository
>>> diagram = parse_repository("/path/to/my-java-project")
>>> print(len(diagram["nodes"]), "classes found")
>>> print(len(diagram["edges"]), "relationships found")

The returned dict follows the project's standard schema::

    {
        "nodes": [{"type": ..., "name": ..., "node_id": ..., ...}],
        "edges": [{"node_id_from": ..., "node_id_to": ...,
                   "description": ..., "subdescription": ..., ...}]
    }

For the full pipeline that also attaches method signatures and field
descriptions from Doxygen, see ``doxygen_extractor.py`` and
``merge_diagram.py``.
"""

from __future__ import annotations

import os
import re
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any

import javalang


# ---------------------------------------------------------------------------
# Primitive Java types — never resolved to project classes
# ---------------------------------------------------------------------------

_PRIMITIVES = {
    "int", "long", "short", "byte",
    "float", "double", "boolean", "char", "void",
}

# ---------------------------------------------------------------------------
# Declaration node types for enclosing-class detection
# ---------------------------------------------------------------------------

_DECL_NODES = (
    javalang.tree.ClassDeclaration,
    javalang.tree.InterfaceDeclaration,
    javalang.tree.EnumDeclaration,
    javalang.tree.AnnotationDeclaration,
)


# ===========================================================================
# Low-level helpers
# ===========================================================================

def _build_fqn(package: str, class_name: str) -> str:
    """Join package and class name into a fully-qualified name."""
    return f"{package}.{class_name}" if package else class_name


def _check_visibility(modifiers: set[str] | None) -> str:
    if not modifiers:
        return ""
    for vis in ("public", "private", "protected"):
        if vis in modifiers:
            return vis
    return ""


def _get_uml_type(java_type: str) -> str:
    """Map Java primitive type names to UML equivalents."""
    _MAP = {
        "int": "Integer", "boolean": "Boolean",
        "float": "Real", "void": "OclVoid",
        "double": "Real", "char": "String", "long": "Integer",
    }
    return _MAP.get(java_type, java_type)


def _construct_type_print(names: list[str]) -> str:
    """Build a human-readable type string from a list of type-name tokens."""
    result, end, complex_type = "", "", False
    for name in reversed(names):
        if name in ("ArrayList", "List"):
            result += "Sequence("; end += ")"; complex_type = True
        elif name == "HashSet":
            result += "Set("; end += ")"; complex_type = True
        elif name == "HashMap":
            result += "Map("; end += ")"; complex_type = True
        else:
            if complex_type:
                result += ("," if result and result[-1] != "(" else "") + name
            else:
                result += name
    return result + end


def _extract_names(type3_str: str) -> tuple[str, str]:
    names: list[str] = []
    pos = 0
    while True:
        idx = type3_str.find("name=", pos)
        if idx == -1:
            break
        s = idx + 5
        e = type3_str.find(",", s)
        if e == -1:
            break
        names.append(type3_str[s:e])
        pos = e + 1
    type2 = names[0] if names else ""
    return type2, _construct_type_print(names)


def _extract_generic_types(type_node: Any) -> list[str]:
    """Recursively collect type argument names from a javalang ReferenceType."""
    result: list[str] = []
    if isinstance(type_node, javalang.tree.ReferenceType) and type_node.arguments:
        for arg in type_node.arguments:
            if arg and getattr(arg, "type", None):
                if getattr(arg.type, "name", None):
                    result.append(arg.type.name)
                result.extend(_extract_generic_types(arg.type))
    return list(set(result))


def _is_array_type(type3_str: str) -> bool:
    m = re.search(r"dimensions=(\[[^\]]*\])", type3_str)
    return bool(m) and m.group(1) != "[]"


def _enclosing_type_names(path: list[Any], current_node: Any = None) -> list[str]:
    """Return enclosing class names (outer → inner) for a node in the AST."""
    return [
        n.name
        for n in path
        if n is not current_node
        and isinstance(n, _DECL_NODES)
        and getattr(n, "name", None)
    ]


# ===========================================================================
# Single-file parser
# ===========================================================================

def _parse_constructor(member: javalang.tree.ConstructorDeclaration) -> dict[str, Any]:
    ctor: dict[str, Any] = {
        "name": member.name,
        "Visibility": _check_visibility(member.modifiers),
        "parameters": [],
    }
    for param in member.parameters:
        gen = _extract_generic_types(param.type)
        ctor["parameters"].append({
            "typeprint": _get_uml_type(param.type.name),
            "name": param.name,
            "type": param.type.name,
            "type3_arguments": gen,
        })
    return ctor


def _parse_field(member: javalang.tree.FieldDeclaration) -> list[dict[str, Any]]:
    fields: list[dict[str, Any]] = []
    for decl in member.declarators:
        elem_type = ""
        if (
            isinstance(member.type, javalang.tree.ReferenceType)
            and member.type.arguments
            and member.type.arguments[0]
            and member.type.arguments[0].type
        ):
            elem_type = member.type.arguments[0].type.name
        if elem_type:
            type2, typeprint = _extract_names(str(member.type))
        else:
            typeprint = member.type.name
            type2 = elem_type
        gen = _extract_generic_types(member.type)
        mods = member.modifiers or set()
        fields.append({
            "name": decl.name,
            "IsStatic": "static" if "static" in mods else "",
            "IsAbstract": "abstract" if "abstract" in mods else "",
            "Visibility": _check_visibility(mods),
            "type": member.type.name,
            "type2": type2,
            "type3": str(member.type),
            "type3_arguments": gen,
            "typeprint": _get_uml_type(typeprint),
        })
    return fields


def _parse_method(member: javalang.tree.MethodDeclaration) -> dict[str, Any]:
    return_type = ""
    if (
        isinstance(member.return_type, javalang.tree.ReferenceType)
        and member.return_type.arguments
        and member.return_type.arguments[0]
        and member.return_type.arguments[0].type
    ):
        return_type = member.return_type.arguments[0].type.name
    if return_type:
        type2, typeprint = _extract_names(str(member.return_type))
    else:
        typeprint = member.return_type.name if member.return_type else "OclVoid"
        type2 = return_type
    ret_gen = _extract_generic_types(member.return_type)
    mods = member.modifiers or set()
    method: dict[str, Any] = {
        "name": member.name,
        "Visibility": _check_visibility(mods),
        "IsStatic": "static" if "static" in mods else "",
        "IsAbstract": "abstract" if "abstract" in mods else "",
        "returnType": member.return_type.name if member.return_type else "OclVoid",
        "returnType2": type2,
        "returnType3": str(member.return_type),
        "type3_arguments": ret_gen,
        "returntypeprint": _get_uml_type(typeprint),
        "parameters": [],
        "localVariables": [],
    }
    for param in (member.parameters or []):
        elem_type = ""
        if (
            isinstance(param.type, javalang.tree.ReferenceType)
            and param.type.arguments
            and param.type.arguments[0]
            and param.type.arguments[0].type
        ):
            elem_type = param.type.arguments[0].type.name
        if elem_type:
            t2, tp = _extract_names(str(param.type))
        else:
            tp = param.type.name
            t2 = elem_type
        pg = _extract_generic_types(param.type)
        method["parameters"].append({
            "name": param.name,
            "type": param.type.name,
            "type2": t2,
            "type3": str(param.type),
            "type3_arguments": pg,
            "typeprint": _get_uml_type(tp),
        })
    if member.body:
        for _, child in member.filter(javalang.tree.LocalVariableDeclaration):
            for decl in child.declarators:
                elem_type = ""
                vt = child.type
                if (
                    isinstance(vt, javalang.tree.ReferenceType)
                    and vt.arguments
                    and vt.arguments[0]
                    and vt.arguments[0].type
                ):
                    elem_type = vt.arguments[0].type.name
                if elem_type:
                    t2, tp = _extract_names(str(child.type))
                else:
                    tp = child.type.name
                    t2 = elem_type
                lg = _extract_generic_types(child.type)
                method["localVariables"].append({
                    "name": decl.name,
                    "type": child.type.name,
                    "type2": t2,
                    "type3": str(child.type),
                    "type3_arguments": lg,
                    "typeprint": _get_uml_type(tp),
                })
    return method


def _parse_java_code(
    java_code: str,
) -> tuple[str, list[str], list[dict[str, Any]]]:
    """Parse one .java source file.

    Returns:
        (package_name, imports, class_info_list)

    Raises:
        javalang.parser.JavaSyntaxError / LexerError on unparseable files.
    """
    tree = javalang.parse.parse(java_code)
    package_name: str = tree.package.name if tree.package else ""
    imports: list[str] = [
        (f"{imp.path}.*" if imp.wildcard else imp.path)
        for imp in tree.imports
    ]
    class_info: list[dict[str, Any]] = []

    for path, node in tree:
        if isinstance(node, javalang.tree.ClassDeclaration):
            enclosing = _enclosing_type_names(path, current_node=node)
            nested_name = ".".join(enclosing + [node.name]) if enclosing else node.name
            data: dict[str, Any] = {
                "ClassInterface": "Class",
                "name": node.name,
                "nested_name": nested_name,
                "enclosing": enclosing,
                "Visibility": _check_visibility(node.modifiers),
                "IsStatic": "static" if node.modifiers and "static" in node.modifiers else "",
                "IsAbstract": "abstract" if node.modifiers and "abstract" in node.modifiers else "",
                "superclass": node.extends.name if node.extends else None,
                "interfaces": [i.name for i in (node.implements or [])],
                "constructors": [],
                "variables": [],
                "methods": [],
            }
            for member in node.body:
                if isinstance(member, javalang.tree.ConstructorDeclaration):
                    data["constructors"].append(_parse_constructor(member))
                elif isinstance(member, javalang.tree.FieldDeclaration):
                    data["variables"].extend(_parse_field(member))
                elif isinstance(member, javalang.tree.MethodDeclaration):
                    data["methods"].append(_parse_method(member))
            data["package"] = package_name
            data["imports"] = imports
            class_info.append(data)

        elif isinstance(node, javalang.tree.InterfaceDeclaration):
            enclosing = _enclosing_type_names(path, current_node=node)
            nested_name = ".".join(enclosing + [node.name]) if enclosing else node.name
            extends_list: list[str] = []
            if node.extends:
                extends_list = (
                    [e.name for e in node.extends]
                    if isinstance(node.extends, list)
                    else [node.extends.name]
                )
            data = {
                "ClassInterface": "Interface",
                "name": node.name,
                "nested_name": nested_name,
                "enclosing": enclosing,
                "Visibility": _check_visibility(node.modifiers),
                "IsStatic": "static" if node.modifiers and "static" in node.modifiers else "",
                "IsAbstract": "abstract" if node.modifiers and "abstract" in node.modifiers else "",
                "superclass": extends_list if extends_list else None,
                "variables": [],
                "methods": [],
            }
            for member in node.body:
                if isinstance(member, javalang.tree.FieldDeclaration):
                    data["variables"].extend(_parse_field(member))
                elif isinstance(member, javalang.tree.MethodDeclaration):
                    data["methods"].append(_parse_method(member))
            data["package"] = package_name
            data["imports"] = imports
            class_info.append(data)

    return package_name, imports, class_info


# ===========================================================================
# Cross-package type resolution
# ===========================================================================

def _split_fqn(full_name: str, pkg: str) -> list[str]:
    """Split FQN into class-name segments after removing the package prefix.

    Example::
        _split_fqn("com.p.Outer.Inner", "com.p")  ->  ["Outer", "Inner"]
    """
    prefix = (pkg + ".") if pkg else ""
    rest = full_name[len(prefix):] if prefix and full_name.startswith(prefix) else full_name
    return rest.split(".")


def resolve_type_to_fqn(
    type_name: str,
    class_index: dict[str, set[str]],
    current_package: str,
    imports: list[str],
    current_class_full: str = "",
    full_name_set: set[str] | None = None,
) -> str:
    """Resolve a simple or dotted type name to a fully-qualified class name.

    Resolution order:
    1. Enclosing class chain (inner class lookup).
    2. Current package.
    3. Explicit and wildcard imports.
    4. Project-unique (only one class with that short name in the whole project).

    Returns the original ``type_name`` unchanged if resolution fails.
    """
    if not type_name or type_name in _PRIMITIVES:
        return type_name

    fns = full_name_set or set()

    # Dotted name — treat as potentially qualified
    if "." in type_name:
        if type_name in fns:
            return type_name
        cand = _build_fqn(current_package, type_name)
        if cand in fns:
            return cand
        for imp in imports:
            if not imp.endswith(".*") and imp.endswith("." + type_name) and imp in fns:
                return imp
        return type_name

    # Enclosing class chain: e.g. inside com.p.Outer.Deep, try
    # com.p.Outer.Deep.Inner → com.p.Outer.Inner → com.p.Inner
    if current_class_full:
        chain = _split_fqn(current_class_full, current_package)
        for i in range(len(chain), 0, -1):
            cand_nested = ".".join(chain[:i] + [type_name])
            cand_full = _build_fqn(current_package, cand_nested)
            if cand_full in class_index.get(type_name, set()):
                return cand_full

    # Current package (top-level)
    cand = _build_fqn(current_package, type_name)
    if cand in class_index.get(type_name, set()):
        return cand

    # Explicit and wildcard imports
    explicit: dict[str, str] = {}
    wildcards: list[str] = []
    for imp in imports:
        if imp.endswith(".*"):
            wildcards.append(imp[:-2])
        else:
            explicit[imp.rsplit(".", 1)[-1]] = imp
    if type_name in explicit:
        return explicit[type_name]
    for pkg in wildcards:
        cand = f"{pkg}.{type_name}"
        if cand in class_index.get(type_name, set()):
            return cand

    # Project-unique
    candidates = class_index.get(type_name, set())
    if len(candidates) == 1:
        return next(iter(candidates))

    return type_name


def normalize_types(
    all_classes: list[dict[str, Any]],
    class_index: dict[str, set[str]],
    full_name_set: set[str],
) -> None:
    """Resolve all type references in-place to FQCNs.

    Modifies ``all_classes`` in-place. Covers: superclass / interfaces,
    field types and generic args, constructor parameter types and generic args,
    method return types and generic args, method parameter types and generic
    args, local variable types and generic args.
    """
    for cls in all_classes:
        pkg = cls.get("package", "")
        imports = cls.get("imports", [])
        current_full = cls.get("name", "")

        def resolve(t: str) -> str:
            return resolve_type_to_fqn(
                t, class_index, pkg, imports,
                current_class_full=current_full,
                full_name_set=full_name_set,
            )

        sc = cls.get("superclass")
        if sc is not None:
            cls["superclass"] = [resolve(x) for x in sc] if isinstance(sc, list) else resolve(sc)

        cls["interfaces"] = [resolve(i) for i in cls.get("interfaces", [])]

        for var in cls.get("variables", []):
            if var.get("type"):
                var["type"] = resolve(var["type"])
            var["type3_arguments"] = [resolve(a) for a in var.get("type3_arguments", [])]

        for ctor in cls.get("constructors", []):
            for param in ctor.get("parameters", []):
                if param.get("type"):
                    param["type"] = resolve(param["type"])
                param["type3_arguments"] = [resolve(a) for a in param.get("type3_arguments", [])]

        for method in cls.get("methods", []):
            if method.get("returnType"):
                method["returnType"] = resolve(method["returnType"])
            method["type3_arguments"] = [resolve(a) for a in method.get("type3_arguments", [])]
            for param in method.get("parameters", []):
                if param.get("type"):
                    param["type"] = resolve(param["type"])
                param["type3_arguments"] = [resolve(a) for a in param.get("type3_arguments", [])]
            for lv in method.get("localVariables", []):
                if lv.get("type"):
                    lv["type"] = resolve(lv["type"])
                lv["type3_arguments"] = [resolve(a) for a in lv.get("type3_arguments", [])]


# ===========================================================================
# Relationship extraction
# ===========================================================================

def _build_relationships(class_data: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Extract UML relationships from a list of class/interface dicts.

    Covers Inheritance (Extends / Implements), Association (field types),
    and Dependency (method parameters, return types, constructor parameters,
    local variables) — all with generic type argument expansion.
    """
    known: set[str] = {
        item["name"]
        for item in class_data
        if item.get("ClassInterface") in ("Class", "Interface")
    }
    is_known = known.__contains__
    rels: list[dict[str, Any]] = []

    for item in class_data:
        if item.get("ClassInterface") not in ("Class", "Interface"):
            continue
        name = item["name"]

        # Inheritance
        sc = item.get("superclass")
        if sc:
            for sup in (sc if isinstance(sc, list) else [sc]):
                if is_known(sup):
                    rels.append({"Relationship": "Inheritance", "Source": name,
                                 "Target": sup, "Comment": "Extends"})
        if item.get("ClassInterface") == "Class":
            for iface in item.get("interfaces", []):
                if is_known(iface):
                    rels.append({"Relationship": "Inheritance", "Source": name,
                                 "Target": iface, "Comment": "Implements"})

        # Associations (field types)
        for var in item.get("variables", []):
            vt = var.get("type")
            if vt and is_known(vt):
                mult = "0..*" if _is_array_type(var.get("type3", "")) else "0..1"
                rels.append({"Relationship": "Association", "Source": name, "Target": vt,
                             "Multiplicity1": mult, "Role1": var["name"], "Comment": var["name"]})
            for arg in var.get("type3_arguments", []):
                if is_known(arg):
                    rels.append({"Relationship": "Association", "Source": name, "Target": arg,
                                 "Multiplicity1": "0..*", "Role1": var["name"], "Comment": var["name"]})

        # Constructor dependencies
        for ctor in item.get("constructors", []):
            for param in ctor.get("parameters", []):
                pt = param.get("type")
                if pt and is_known(pt):
                    rels.append({"Relationship": "Dependency",
                                 "DependencySubtype": "CONSTRUCTOR_PARAMETER",
                                 "Comment": f"function {ctor['name']}; variable {param['name']}",
                                 "Source": name, "Target": pt, "Role1": param["name"]})
                for arg in param.get("type3_arguments", []):
                    if is_known(arg):
                        rels.append({"Relationship": "Dependency",
                                     "DependencySubtype": "GENERIC_CONSTRUCTOR_PARAMETER",
                                     "Comment": f"function {ctor['name']}; variable {param['name']}",
                                     "Source": name, "Target": arg, "Role1": param["name"]})

        # Method dependencies
        for method in item.get("methods", []):
            ret = method.get("returnType")
            if ret and is_known(ret):
                rels.append({"Relationship": "Dependency", "DependencySubtype": "RETURN_TYPE",
                             "Comment": f"function {method['name']}", "Source": name,
                             "Target": ret, "Role1": ""})
            for arg in method.get("type3_arguments", []):
                if is_known(arg):
                    rels.append({"Relationship": "Dependency", "DependencySubtype": "GENERIC_RETURN_TYPE",
                                 "Comment": f"function {method['name']}", "Source": name,
                                 "Target": arg, "Role1": ""})
            for param in method.get("parameters", []):
                pt = param.get("type")
                if pt and is_known(pt):
                    rels.append({"Relationship": "Dependency", "DependencySubtype": "PARAMETER_TYPE",
                                 "Comment": f"function {method['name']}; variable {param['name']}",
                                 "Source": name, "Target": pt, "Role1": param["name"]})
                for arg in param.get("type3_arguments", []):
                    if is_known(arg):
                        rels.append({"Relationship": "Dependency",
                                     "DependencySubtype": "GENERIC_PARAMETER_TYPE",
                                     "Comment": f"function {method['name']}; variable {param['name']}",
                                     "Source": name, "Target": arg, "Role1": param["name"]})
            for lv in method.get("localVariables", []):
                lvt = lv.get("type")
                if lvt and is_known(lvt):
                    rels.append({"Relationship": "Dependency", "DependencySubtype": "LOCAL_VARIABLE_TYPE",
                                 "Comment": f"function {method['name']}; variable {lv['name']}",
                                 "Source": name, "Target": lvt, "Role1": lv["name"]})
                for arg in lv.get("type3_arguments", []):
                    if is_known(arg):
                        rels.append({"Relationship": "Dependency",
                                     "DependencySubtype": "GENERIC_LOCAL_VARIABLE_TYPE",
                                     "Comment": f"function {method['name']}; variable {lv['name']}",
                                     "Source": name, "Target": arg, "Role1": lv["name"]})

    return rels


def _build_diagram_json(
    class_data: list[dict[str, Any]],
    relationships: list[dict[str, Any]],
) -> dict[str, Any]:
    """Convert class data and relationships to the project's ``{nodes, edges}`` schema.

    Nodes are minimal (type + name + node_id); ``methods``, ``params``, and
    ``description`` fields are left to the Doxygen extractor. To get a diagram
    enriched with method signatures and field descriptions, run
    ``doxygen_extractor.py`` first and then merge with ``merge_diagram.py``.
    """
    nodes = [
        {
            "type": cls.get("ClassInterface", "Class"),
            "name": cls["name"],
            "node_id": cls["name"],
            "description": None,
            "visibility": cls.get("Visibility") or None,
        }
        for cls in class_data
    ]

    edges: list[dict[str, Any]] = []
    seen: set[tuple] = set()

    for r in relationships:
        source = r.get("Source")
        target = r.get("Target")
        rel_type = r.get("Relationship")

        if rel_type == "Dependency":
            subdesc = r.get("DependencySubtype", "")
            label = r.get("Comment", "")
        elif rel_type == "Association":
            subdesc = r.get("Multiplicity1", "")
            label = r.get("Comment", "")
        elif rel_type == "Inheritance":
            subdesc = r.get("Comment", "")
            label = ""
        else:
            continue

        sig = (source, target, rel_type, subdesc, label)
        if sig in seen:
            continue
        seen.add(sig)

        edge: dict[str, Any] = {
            "node_id_from": source,
            "node_id_to": target,
            "description": rel_type,
            "subdescription": subdesc,
        }
        if rel_type in ("Dependency", "Association"):
            edge["label"] = label
        edges.append(edge)

    return {"nodes": nodes, "edges": edges}


# ===========================================================================
# Parallel file collection
# ===========================================================================

def _parse_single_file(path: str) -> list[dict[str, Any]]:
    """Parse one .java file; return class list or empty on parse error."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            java_code = f.read()
        _, _, class_info_list = _parse_java_code(java_code)
        return class_info_list
    except (javalang.parser.JavaSyntaxError, javalang.tokenizer.LexerError):
        return []
    except Exception:
        return []


def collect_all_classes(
    root_dir: str,
    max_workers: int | None = None,
) -> tuple[list[dict[str, Any]], dict[str, set[str]], set[str]]:
    """Walk a Java project and parse all ``.java`` files in parallel.

    Args:
        root_dir: Path to the project root directory.
        max_workers: Number of worker processes; defaults to CPU count.

    Returns:
        A 3-tuple ``(all_classes, class_index, full_name_set)`` where:

        - ``all_classes``: flat list of class dicts with FQCNs as ``name``.
        - ``class_index``: ``short_name -> set[fqn]`` lookup.
        - ``full_name_set``: set of all known FQCNs.
    """
    java_files = [
        os.path.join(root, f)
        for root, _, files in os.walk(root_dir)
        for f in files
        if f.endswith(".java")
    ]

    all_classes: list[dict[str, Any]] = []
    class_index: dict[str, set[str]] = defaultdict(set)
    full_name_set: set[str] = set()

    n_workers = max_workers or os.cpu_count() or 1
    with ProcessPoolExecutor(max_workers=n_workers) as executor:
        futures = [executor.submit(_parse_single_file, path) for path in java_files]
        for future in as_completed(futures):
            for cls in future.result():
                nested = cls.get("nested_name") or cls["name"]
                fqn = _build_fqn(cls["package"], nested)
                cls["full_name"] = fqn
                cls["short_name"] = cls["name"]
                cls["name"] = fqn
                all_classes.append(cls)
                class_index[cls["short_name"]].add(fqn)
                full_name_set.add(fqn)

    return all_classes, dict(class_index), full_name_set


# ===========================================================================
# Public entry point
# ===========================================================================

def parse_repository(
    root_dir: str,
    max_workers: int | None = None,
) -> dict[str, Any]:
    """Parse a Java repository and return a UML diagram.

    Steps:

    1. Walk ``root_dir`` and parse all ``.java`` files in parallel.
    2. Resolve all type references to FQCNs using the project namespace.
    3. Extract UML relationships.
    4. Return ``{nodes, edges}`` in the project schema.

    The returned diagram contains minimal node records (``type``, ``name``,
    ``node_id``). For diagrams enriched with method signatures, field
    descriptions, and Doxygen documentation strings, use the full pipeline:
    ``doxygen_extractor.py`` → ``merge_diagram.py``.

    Args:
        root_dir: Path to the root of the Java project.
        max_workers: Maximum parallel worker processes (defaults to CPU count).

    Returns:
        ``{"nodes": [...], "edges": [...]}``
    """
    all_classes, class_index, full_name_set = collect_all_classes(
        root_dir, max_workers=max_workers
    )
    normalize_types(all_classes, class_index, full_name_set)
    relationships = _build_relationships(all_classes)
    return _build_diagram_json(all_classes, relationships)
