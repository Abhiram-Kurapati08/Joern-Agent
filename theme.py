import re

# Only change SVG paint attributes in previews. Keep original exports intact.
PALETTE = {
    b'#ffd2c2': b'#783e32',
    b'#f8fafc': b'#061923', b'#e0f2fe': b'#133949',
    b'#38a3c4': b'#42ceab', b'#123456': b'#edf9ff',
    b'#637b99': b'#789eaf', b'#08665d': b'#81eacc',
}


def graph_theme(data):
    return re.sub(rb'((?:fill|stroke)=")(#[0-9a-fA-F]{6})"',
                  lambda m: m[1] + PALETTE.get(m[2].lower(), m[2]) + b'"', data)
