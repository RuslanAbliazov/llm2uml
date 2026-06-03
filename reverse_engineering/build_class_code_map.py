import os
import json
import javalang
import argparse
from pathlib import Path


def extract_class_source(java_code: str, start_line: int) -> str:
    lines = java_code.splitlines()
    i = start_line - 1

    while i < len(lines) and '{' not in lines[i]:
        i += 1

    if i >= len(lines):
        return ""

    start = i
    brace_count = 0
    found_start = False

    for j in range(i, len(lines)):
        line = lines[j]

        for char in line:
            if char == '{':
                brace_count += 1
                found_start = True
            elif char == '}':
                brace_count -= 1

        if found_start and brace_count == 0:
            return "\n".join(lines[start:j + 1])

    return ""


def build_fqn(package: str, class_stack: list) -> str:
    class_path = ".".join(class_stack)
    return f"{package}.{class_path}" if package else class_path


def process_file(path: str):
    with open(path, "r", encoding="utf-8") as f:
        java_code = f.read()

    try:
        tree = javalang.parse.parse(java_code)
    except:
        return {}

    package = tree.package.name if tree.package else ""
    result = {}

    class_stack = []

    for path, node in tree:
        # вход в класс / интерфейс
        if isinstance(node, (javalang.tree.ClassDeclaration,
                             javalang.tree.InterfaceDeclaration)):
            class_stack.append(node.name)

            if node.position:
                fqn = build_fqn(package, class_stack)
                source = extract_class_source(java_code, node.position.line)
                result[fqn] = source

        # выход из класса — важно!
        # path — это путь к ноде, используем его длину для контроля
        # если следующая нода не глубже — значит выходим
        while class_stack and (
            not path or
            not any(isinstance(p, (javalang.tree.ClassDeclaration,
                                   javalang.tree.InterfaceDeclaration)) and p.name == class_stack[-1]
                    for p in path)
        ):
            class_stack.pop()

    return result


def process_repo(root_dir: str):
    class_map = {}

    for root, _, files in os.walk(root_dir):
        for file in files:
            if not file.endswith(".java"):
                continue

            path = os.path.join(root, file)
            file_map = process_file(path)

            class_map.update(file_map)

    return class_map


def save_result(class_map: dict, output_path: Path):
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(class_map, f, indent=2, ensure_ascii=False)


def process_single_repo(repo_path: Path, output_dir: Path):
    class_map = process_repo(str(repo_path))

    output_file = output_dir / f"{repo_path.name}_class_code_map.json"
    save_result(class_map, output_file)

    print(f"[OK] {repo_path} -> {output_file} ({len(class_map)} classes)")


def process_multiple_repos(parent_dir: Path, output_dir: Path):
    repos = [p for p in parent_dir.iterdir() if p.is_dir()]

    if not repos:
        print(f"[WARN] No repositories found in {parent_dir}")
        return

    for repo in repos:
        process_single_repo(repo, output_dir)


def main():
    parser = argparse.ArgumentParser(
        description="Build JSON mapping: Full Class Name -> Source Code"
    )

    parser.add_argument(
        "--input",
        type=str,
        help="Path to a repository OR directory with repositories"
    )

    parser.add_argument(
        "--mode",
        choices=["single", "multi"],
        default="single",
        help="Processing mode: single repo or directory of repos"
    )

    parser.add_argument(
        "--output",
        type=str,
        default=None,
        help="Output directory (default: рядом с входом)"
    )

    args = parser.parse_args()

    input_path = Path(args.input).resolve()

    if not input_path.exists():
        print(f"[ERROR] Path does not exist: {input_path}")
        return

    if args.output:
        output_dir = Path(args.output).resolve()
    else:
        output_dir = input_path.parent / "class_code_maps"

    output_dir.mkdir(parents=True, exist_ok=True)

    print(f"[INFO] Input: {input_path}")
    print(f"[INFO] Output dir: {output_dir}")
    print(f"[INFO] Mode: {args.mode}")

    if args.mode == "single":
        if not input_path.is_dir():
            print("[ERROR] Input must be a directory (repository)")
            return
        process_single_repo(input_path, output_dir)

    elif args.mode == "multi":
        if not input_path.is_dir():
            print("[ERROR] Input must be a directory containing repositories")
            return
        process_multiple_repos(input_path, output_dir)


if __name__ == "__main__":
    main()