"""Tree-sitter C/H extractor for functions, types, and call edges."""

from pathlib import Path

import tree_sitter_c as tsc
from tree_sitter import Language, Parser

C_LANGUAGE = Language(tsc.language())
PARSER = Parser(C_LANGUAGE)


def extract_c_file(base_root: Path, file_path: Path):
    rel = str(file_path.relative_to(base_root))
    data = file_path.read_bytes()
    tree = PARSER.parse(data)
    root = tree.root_node

    funcs, types, calls = [], [], []
    stack = [(root, None)]
    while stack:
        node, current_func = stack.pop()
        if node.type == "function_definition":
            decl = node.child_by_field_name("declarator")
            name = None
            cur = decl
            while cur:
                if cur.type == "identifier":
                    name = data[cur.start_byte:cur.end_byte].decode("utf-8", "replace")
                    break
                cur = cur.child_by_field_name("declarator") or (cur.children[0] if cur.children else None)
            if name:
                body = node.child_by_field_name("body")
                sig = data[node.start_byte:body.start_byte].decode("utf-8", "replace").strip() if body else ""
                funcs.append((rel, name, sig[:200], node.start_point[0] + 1, node.end_point[0] + 1))
                current_func = name
        elif node.type in ("struct_specifier", "enum_specifier", "type_definition"):
            name_node = node.child_by_field_name("name") or node.child_by_field_name("declarator")
            if name_node and node.child_by_field_name("body") is not None:
                tname = data[name_node.start_byte:name_node.end_byte].decode("utf-8", "replace")
                types.append((rel, node.type.replace("_specifier", ""), tname, node.start_point[0] + 1, node.end_point[0] + 1))
        elif node.type == "call_expression" and current_func:
            fn = node.child_by_field_name("function")
            if fn and fn.type == "identifier":
                callee = data[fn.start_byte:fn.end_byte].decode("utf-8", "replace")
                calls.append((rel, current_func, node.start_point[0] + 1, callee, node.start_point[0] + 1))

        for ch in reversed(node.children):
            stack.append((ch, current_func))
    return rel, len(data), data.count(b"\n"), funcs, types, calls
