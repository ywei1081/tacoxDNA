#!/usr/bin/env python3
import json
import io
import dataclasses
import argparse
import re
import sys
import functools


@dataclasses.dataclass
class VHelix:
    scaf: list[list[int]]
    skip: list[int]
    insert: list[int]

    def iter_empty(self):
        """iterate over emptiness of scaffold"""
        for base, connections in enumerate(self.scaf):
            yield base, connections[0] == -1 and connections[2] == -1


@dataclasses.dataclass(eq=True, frozen=True)
class Slot:
    helix: int
    base: int


class SeqWrapper(io.StringIO):
    def read(self, size=-1):
        if len(seg := super().read(size)) < size:
            raise ValueError('Provided sequence is shorter than scaffold strand')
        return seg


class CadnanoDesign:
    def __init__(self, design_json: str, default_to='A'):
        data = json.loads(design_json)['vstrands']
        self._vhelices = {int(v['num']): VHelix(v['scaf'], v['skip'], v['loop']) for v in data}
        # cadnano vhelices is ordered by visual order
        # the order is crutial to determination of start/end of circular strand
        # Explicitly store the order of vhelices
        self.helix_order = [int(v['num']) for v in data]

        assert isinstance(default_to, str) and len(default_to) == 1
        self.default_base = default_to

    def __iter__(self):
        yield from self._vhelices.items()

    @functools.cached_property
    def heads(self):
        unreached_slots: set[Slot] = set()
        heads: list[Slot] = []
        for helix, vh in self:
            unreached_slots.update(Slot(helix, base) for base, empty in vh.iter_empty() if not empty)
        while unreached_slots:
            head = self.find_scaf_head(next(iter(unreached_slots)))
            heads.append(head)
            for slot in self.traverse(head):
                unreached_slots.remove(slot)
        return tuple(heads)

    def find_scaf_head(self, slot: Slot):
        """find begining of scaffold strand"""
        try:
            for slot in self.traverse(slot, reverse=True):
                pass
            assert isinstance(slot, Slot)
            return slot
        except RuntimeError:  # loop
            print('Circular scaffold detected\n'
                  'cadnano "Seq" result may be inconsistent with CIRCULAR scaffold if any edit '
                  'to scaffold was done before or after `Seq` is used. Always re-open the design '
                  'file in cadnano before assigning sequence to circular scaffold.', file=sys.stderr)
            end = self.find_loop_end(slot)
            head = self._scaf_next(end)
            self._vhelices[end.helix].scaf[end.base][2] = -1  # break loop for ease of seq step
            self._vhelices[end.helix].scaf[end.base][3] = -1
            self._vhelices[head.helix].scaf[head.base][0] = -1
            self._vhelices[head.helix].scaf[head.base][1] = -1
            return head

    def _find_3end_base(self, slot: Slot):
        """find the 3'end of current segment, not necessarily end for vhelix which has multiple segments"""
        while True:
            next_slot = self._scaf_next(slot)
            if next_slot.helix != slot.helix:
                break
            slot = next_slot
        return slot

    def find_loop_end(self, start: Slot):
        """find the logical end of a circular scaffold equivalent to `Seq` tool

        The 3'end of bottom-most vhelix is the de facto logical end of a circular strand.
        3'end means right-most base if scaffold goes left to right and left-most base otherwise.
        The "next" base that logical end points to is the first base gets assigned sequence
        by `Seq` tool.
        Note that this is only the case when design is open and loaded without any edit.
        Re-ordering vhelices positions or manually connect/disconnect changes start/end.
        Internally cadnano stores circurlar strand with a start and end that does not get
        re-calculated automatically.
        The rule of thumb above is only valid without edit, as the rule essentially describes
        the behavior of how cadnano load a design json into its internal representation.
        """
        ends: dict[int, int] = {}

        def _update_ends(end: Slot):
            if end.helix not in ends:
                ends[end.helix] = end.base
            elif self.is_forward(end.helix):
                ends[end.helix] = max(ends[end.helix], end.base)
            else:
                ends[end.helix] = min(ends[end.helix], end.base)

        end = self._find_3end_base(start)
        while ends.get(end.helix) != end.base:
            _update_ends(end)
            end = self._find_3end_base(self._scaf_next(end))

        helix = next(helix for helix in reversed(self.helix_order) if helix in ends)
        return Slot(helix, ends[helix])

    def _scaf_prev(self, slot: Slot):
        return Slot(*self._vhelices[slot.helix].scaf[slot.base][:2])

    def _scaf_next(self, slot: Slot):
        return Slot(*self._vhelices[slot.helix].scaf[slot.base][2:])

    def slot_size(self, slot: Slot):
        if self._vhelices[slot.helix].skip[slot.base]:
            return 0
        return 1 + self._vhelices[slot.helix].insert[slot.base]

    @functools.cache
    def is_forward(self, helix: int):
        base = next(base for base, empty in self._vhelices[helix].iter_empty() if not empty)
        if self._vhelices[helix].scaf[base][2] == helix:
            assert self._vhelices[helix].scaf[base][3] == base + 1, 'expect right base as next base'
            return True
        else:
            assert (self._vhelices[helix].scaf[base][0] == helix
                    and self._vhelices[helix].scaf[base][1] == base + 1), 'expect right base as prev base'
            return False

    def traverse(self, start: Slot, reverse=False):
        """will raise RuntimeError when loop is reached"""
        transform = self._scaf_next if not reverse else self._scaf_prev
        current = start
        while current.helix != -1:
            yield current
            current = transform(current)
            if current == start:
                raise RuntimeError('Loop')

    def scaf_size(self, head: Slot):
        return sum(self.slot_size(slot) for slot in self.traverse(head))


class SeqBuilder:
    def __init__(self, design: CadnanoDesign, default_base='A'):
        assert isinstance(default_base, str) and len(default_base) == 1
        self._design = design
        self._seq = {
            helix: [default_base * design.slot_size(Slot(helix, base)) if empty else None
                    for base, empty in vh.iter_empty()] for helix, vh in design
        }

    def _validate_size(self, head: Slot, seq_len: int):
        if (scaf_size := self._design.scaf_size(head)) > seq_len:
            raise ValueError(f'Provided sequence is shorter than scaffold at {head.helix}[{head.base}], '
                             f'expect {scaf_size} bases, only got {seq_len} bases')
        elif scaf_size < seq_len:
            print(f'Provided sequence is longer than ({seq_len} > {scaf_size}) scaffold at '
                  f'{head.helix}[{head.base}], excess will be ignored', file=sys.stderr)

    def apply_seq(self, head: Slot, scaffold_seq: str):
        if head not in self._design.heads:
            raise ValueError(f'Provided head={head} is not a valid head of scaffold strand')
        self._validate_size(head, len(scaffold_seq))
        wrapped_seq = SeqWrapper(scaffold_seq)
        for slot in self._design.traverse(head):
            slot_size = self._design.slot_size(slot)
            self._seq[slot.helix][slot.base] = wrapped_seq.read(slot_size)
            # handle insert (size > 1) on reverse strand
            if slot_size > 1 and not self._design.is_forward(slot.helix):
                self._seq[slot.helix][slot.base] = ''.join(reversed(self._seq[slot.helix][slot.base]))  # type: ignore

    def finalize_seq(self):
        out: list[tuple[int, str]] = []
        for helix in self._design.helix_order:
            if None in (segments := self._seq[helix]):
                head = self._design.find_scaf_head(Slot(helix, segments.index(None)))
                raise ValueError(f'Scaffold {head.helix}[{head.base}] has not been assigned seq')
            out.append((helix, ''.join(segments)))  # type: ignore
        return out


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Generate per-helix sequence for tacoxDNA from single scaffold sequence. '
                                     'In case you see `WARNING: Cannot change sequence: lengths don\'t match...` from tacoxDNA, '
                                     'there is likely a bug with this script and please reach out')
    parser.add_argument('design', metavar='design.json', help='cadnano design file')
    parser.add_argument('--output', metavar='out.txt', help='Output file to write sequence for helices')
    parser.add_argument('sequence', nargs='+',
                        help='Sequence of scaffold, must not contain charaters other than whitespace or DNA base letters. '
                        'Will merge into one if provided in multiple segments. '
                        'Use bash syntax like "$(cat scaffold.txt)" if sequence is store in file.')
    args = parser.parse_args()
    with open(args.design, 'rt', encoding='utf-8') as f:
        design = CadnanoDesign(f.read())
    sequence = re.sub(r'\s', '', ''.join(args.sequence))

    builder = SeqBuilder(design)
    if len(design.heads) > 1:
        raise ValueError('CLI supports single scaffold only, for multi-scaffold, use API instead')
    elif len(design.heads) == 0:
        raise ValueError('No scaffold found')

    builder.apply_seq(design.find_scaf_head(design.heads[0]), sequence)
    helix_seq = builder.finalize_seq()

    for helix, seq in helix_seq:
        print(helix, seq)
    if args.output:
        with open(args.output, 'wt', encoding='utf-8') as f:
            f.write('\n'.join(seq for _, seq in helix_seq))
            f.write('\n')
    else:
        print('no output file specified, skip writing')
