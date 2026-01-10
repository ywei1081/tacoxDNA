#!/usr/bin/env python3
from build_seq import CadnanoDesign, SeqBuilder
import os
import sys
import json


def main():
    try:
        os.remove('seq.txt')
    except Exception:
        pass

    with open('design.json', 'r') as f:
        design = CadnanoDesign(f.read())

    if len(sys.argv) <= 1:
        scaffolds = {f'{head.helix}[{head.base}]': design.scaf_size(head) for head in design.heads}
        print(json.dumps(scaffolds))
        sys.exit(0)

    sequences = json.loads(sys.argv[1])
    builder = SeqBuilder(design)
    for head in design.heads:
        if seq := sequences.get(f'{head.helix}[{head.base}]'):
            builder.apply_seq(head, seq)
        else:
            builder.apply_seq(head, 'X' * design.scaf_size(head))

    with open('seq.txt', 'wt') as f:
        f.write('\n'.join(s for _, s in builder.finalize_seq()))


if __name__ == '__main__':
    main()
