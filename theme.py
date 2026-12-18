import re

# Only change SVG paint attributes in previews. Keep original exports intact.
PALETTE = {
    b'#f8fafc': b'#fffefa', b'#e0f2fe': b'#f1eaff',
    b'#38a3c4': b'#976dc9', b'#123456': b'#34234d',
    b'#637b99': b'#b55a34', b'#08665d': b'#853d22',
}


def graph_theme(data):
    return re.sub(rb'((?:fill|stroke)=")(#[0-9a-fA-F]{6})"',
                  lambda m: m[1] + PALETTE.get(m[2].lower(), m[2]) + b'"', data)
