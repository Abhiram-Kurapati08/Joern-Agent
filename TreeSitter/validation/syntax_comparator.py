from collections import Counter
import xml.etree.ElementTree as ET


def compare(xml, methods):
    """Compare method name and declaration line, preserving duplicate counts."""
    root = ET.parse(xml)
    keys = {k.get('id'): k.get('attr.name') for k in root.findall('{*}key')}
    joern = Counter()
    for node in root.iterfind('.//{*}node'):
        props = {keys.get(d.get('key')): (d.text or '').strip() for d in node}
        name = props.get('NAME', '')
        if (props.get('labelV') == 'METHOD' and props.get('IS_EXTERNAL') == 'false'
                and name and not name.startswith('<') and props.get('LINE_NUMBER')):
            joern[f"{name} @ {props['LINE_NUMBER']}"] += 1
    if not joern:
        return {'status': 'No comparable Joern methods with line numbers'}
    ts = Counter(f"{m['name']} @ {m['line']}" for m in methods if m['kind']=='method_declaration')
    return {'basis': 'Method name and line, excluding constructors and synthetic names',
            'matched': sum((ts & joern).values()), 'tree_sitter_only': list((ts-joern).elements()),
            'joern_only': list((joern-ts).elements())}
