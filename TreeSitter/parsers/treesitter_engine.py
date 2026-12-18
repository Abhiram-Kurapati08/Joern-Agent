from tree_sitter import Language, Parser
import tree_sitter_java
import json

DECLARATIONS = {'method_declaration','constructor_declaration','compact_constructor_declaration'}


def parse(data):
    root = Parser(Language(tree_sitter_java.language())).parse(data).root_node
    info = dict(methods=[], imports=[], calls=[], diagnostics=[], has_errors=root.has_error)
    scopes = [('Whole file', root)]
    stack = [(root, 'File / initializer')]
    while stack:
        node, owner = stack.pop()
        line = node.start_point.row + 1
        if node.is_error or node.is_missing:
            info['diagnostics'].append(dict(line=line, column=node.start_point.column+1,
                                            kind='missing '+node.type if node.is_missing else 'ERROR'))
        name = node.child_by_field_name('name')
        if node.type in DECLARATIONS and name:
            identifier = name.text.decode('utf8')
            owner = f'{identifier} (L{name.start_point.row+1})'
            scopes.append((owner, node))
            info['methods'].append(dict(name=identifier, line=name.start_point.row+1, kind=node.type))
        elif node.type == 'import_declaration':
            info['imports'].append(dict(line=line, text=node.text.decode('utf8')))
        elif node.type == 'method_invocation' and name:
            receiver = node.child_by_field_name('object')
            info['calls'].append(dict(line=line, caller=owner, name=name.text.decode('utf8'),
                                      receiver=receiver.text.decode('utf8') if receiver else ''))
        stack.extend((c, owner) for c in reversed(node.children))
    return info, scopes


def quote(text):
    return json.dumps(text, ensure_ascii=False)


def syntax_dot(root, title, named):
    lines = ['digraph '+quote(title)+' {']
    stack = [(root, None)]
    index = 0
    while stack:
        node, parent = stack.pop()
        if named and (not node.is_named or node.type in ('line_comment','block_comment')):
            continue
        index += 1
        label = node.type
        if node.child_count == 0 and node.is_named:
            label += '\n' + node.text.decode('utf8')[:60]
        color = '#ffd2c2' if node.is_error or node.is_missing else '#e0f2fe'
        lines.append(f'n{index} [label={quote(label)},fillcolor="{color}"];')
        if parent:
            lines.append(f'n{parent} -> n{index};')
        stack.extend((child, index) for child in reversed(node.children))
    return '\n'.join(lines + ['}'])


def references(info, filename, kind):
    lines = ['digraph "Whole file" {', 'rankdir=LR;']
    for i, entry in enumerate(info[kind]):
        source = entry.get('caller', filename)
        target = entry['text'] if kind=='imports' else entry['name']+'()'
        lines.append(f'n{i} [label={quote(target)}];')
        lines.append(f'{quote(source)} -> n{i} [label="L{entry["line"]}"];')
    return '\n'.join(lines + ['}'])
