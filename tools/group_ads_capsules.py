#!/usr/bin/env python3
"""
ADS (Air Defense Shelter) Capsule Tool

Groups near shelters and writes, per zoom level, one node per group that says
how many people its shelters hold together. The style draws it as a capsule:

    ads13 ... ads16 = 0, 100, 1000, 5000, 10000, 20000, 50000, 100000   at least

- Z13-Z15: every shelter is in a group (radius about 600 m, 300 m, 150 m)
- Z16: only groups of five or more within about 75 m. --members writes the
  shelters again with ads16in=yes on those in such a group, so that the style
  leaves them out at Z16; the others keep their own icon
- Z17: all individual shelters

The rules and numbers are those of osm_scripts/poi_groups.py in taiwan-topo;
change both together. That map also keeps capsules clear of other places, which
this one does not have.
"""

import argparse
import collections
import heapq
import math
import os
import re
import xml.etree.ElementTree as ET

import numpy as np

ZOOMS = (13, 14, 15, 16)
RADIUS = 34.4       # of a group, in pixels of a 256-pixel tile map
JOIN = 1.5          # a point just outside a circle still joins, up to this many radii
LAST_ZOOM = 16
LAST_MIN = 5        # smaller groups stay icons at the last zoom
WIDTHS = {100000: 55, 50000: 47, 20000: 47, 10000: 47, 5000: 47, 1000: 47, 100: 53, 0: 18}
HEIGHT = 20
COVER = 1000        # cost of covering another capsule, against pixels moved
CELL = 80
GRID = np.array([(i * 12, j * 10) for i in range(-4, 5) for j in range(-4, 5)], float)
MAX_SPOTS = 60      # members tried as the place of a capsule

# the counties' lists name the column differently
PEOPLE_KEYS = (
    'desc:可容納人數', 'desc:容量', 'desc:容量自動計算', 'desc:新計算容量值', 'desc:新計算容量', 'desc:分配容量',
)


def people(tags):
    for key in PEOPLE_KEYS:
        number = re.fullmatch(r'(\d+)(\.\d+)?', re.sub(r'[,\s人]', '', tags.get(key, '')))
        if number:
            return int(number[1])
    number = re.search(r'\((\d+)\)$', tags.get('name', ''))
    return int(number[1]) if number else 0


def load(root):
    """[(lon, lat, people)] of the nodes of an OSM file, in its order."""
    points, seen = [], set()
    for node in root.iter('node'):
        lon, lat = round(float(node.get('lon')), 7), round(float(node.get('lat')), 7)
        tags = {t.get('k'): t.get('v') for t in node.iter('tag')}
        # some places are listed twice; count their people once
        same = (lon, lat, frozenset(tags.items()))
        points.append((lon, lat, 0 if same in seen else people(tags)))
        seen.add(same)
    return points


def project(points, zoom):
    """Web Mercator pixels at zoom, y down."""
    p = np.array([q[:2] for q in points], float).reshape(-1, 2)
    size = 256 * 2 ** zoom
    y = 0.5 - np.arcsinh(np.tan(np.radians(p[:, 1]))) / (2 * math.pi)
    return np.column_stack(((p[:, 0] + 180) / 360 * size, y * size))


def unproject(x, y, zoom):
    size = 256 * 2 ** zoom
    return x / size * 360 - 180, math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / size))))


def group(xy, least):
    """Lists of indices into xy: circles over the densest spots first, then
    every point joins the nearest centre. Groups below least are left out."""
    grid = collections.defaultdict(list)
    for i, (x, y) in enumerate(xy):
        grid[int(x // RADIUS), int(y // RADIUS)].append(i)

    def within(x, y):
        cx, cy = int(x // RADIUS), int(y // RADIUS)
        return [
            j for a in (cx - 1, cx, cx + 1) for b in (cy - 1, cy, cy + 1) for j in grid.get((a, b), ())
            if math.hypot(xy[j][0] - x, xy[j][1] - y) <= RADIUS
        ]

    near = [within(x, y) for x, y in xy]
    free = [True] * len(xy)
    centres = collections.defaultdict(list)
    heap = [(-len(n), i) for i, n in enumerate(near)]
    heapq.heapify(heap)
    while heap:
        count, i = heapq.heappop(heap)
        if not free[i]:
            continue
        members = [j for j in near[i] if free[j]]
        if len(members) < least:
            continue
        if len(members) != -count:
            heapq.heappush(heap, (-len(members), i))
            continue
        centres[int(xy[i][0] // RADIUS), int(xy[i][1] // RADIUS)].append(i)
        for j in members:
            free[j] = False
    groups = collections.defaultdict(list)
    for i, (x, y) in enumerate(xy):
        cx, cy = int(x // RADIUS), int(y // RADIUS)
        best = min((
            (math.hypot(xy[j][0] - x, xy[j][1] - y), j)
            for a in range(cx - 2, cx + 3) for b in range(cy - 2, cy + 3) for j in centres.get((a, b), ())
        ), default=(math.inf, 0))
        if best[0] <= JOIN * RADIUS:
            groups[best[1]].append(i)
    return [g for g in groups.values() if len(g) >= least]


def spot(members, width, placed):
    """Where to put a capsule: near the middle of its members, close to one of
    them, and clear of the capsules in placed."""
    middle = members.mean(0)
    spots = members[::math.ceil(len(members) / MAX_SPOTS)]
    cand = np.vstack((spots, middle + GRID))
    cost = np.hypot(*(cand - middle).T)
    cost[len(spots):] += 15  # a real place is the better spot
    dist = np.sqrt(((cand[:, None] - spots[None]) ** 2).sum(2)).min(1)
    cost += np.maximum(0, dist - 10) * 4
    cx, cy = int(middle[0] // CELL), int(middle[1] // CELL)
    near = [q for a in range(cx - 2, cx + 3) for b in range(cy - 2, cy + 3) for q in placed.get((a, b), ())]
    if near:
        q = np.array(near)
        dx = np.abs(cand[:, None, 0] - q[None, :, 0])
        dy = np.abs(cand[:, None, 1] - q[None, :, 1])
        cost += COVER * ((dx < (width + q[:, 2]) / 2 + 2) & (dy < HEIGHT)).sum(1)
    return cand[cost.argmin()]


def capsules(points, groups, zoom):
    """[(lon, lat, number)], the capsules with the most people placed first."""
    xy = project(points, zoom)
    placed = collections.defaultdict(list)
    result = []
    for total, g in sorted(((sum(points[i][2] for i in g), g) for g in groups), key=lambda t: (-t[0], t[1])):
        number = next(n for n in WIDTHS if total >= n)
        x, y = spot(xy[g], WIDTHS[number], placed)
        placed[int(x // CELL), int(y // CELL)].append((x, y, WIDTHS[number]))
        result.append((*unproject(x, y, zoom), number))
    return result


def write_capsules(nodes, zoom, outfile):
    root = ET.Element('osm', version='0.6', generator=f'ads-capsule-z{zoom}')
    for i, (lon, lat, number) in enumerate(nodes):
        node = ET.SubElement(root, 'node', id=str(-5000 - i), visible='true', lat=f'{lat:.7f}', lon=f'{lon:.7f}')
        ET.SubElement(node, 'tag', k=f'ads{zoom}', v=str(number))
    ET.indent(root)
    ET.ElementTree(root).write(outfile, encoding='utf-8', xml_declaration=True)


def main():
    parser = argparse.ArgumentParser(description='Group ADS nodes into capsules of how many people they hold')
    parser.add_argument('input_file', help='Input OSM file path')
    parser.add_argument('--output-dir', default='build', help='Output directory for capsule files')
    parser.add_argument('--zoom-levels', nargs='*', type=int, choices=ZOOMS, default=[],
                        help='Zoom levels to write <input>_CAPSULE_Z<zoom>.osm for')
    parser.add_argument('--members', metavar='FILE',
                        help='Also write the input here, with ads16in=yes on the nodes a Z16 capsule stands for')
    args = parser.parse_args()

    tree = ET.parse(args.input_file)
    points = load(tree.getroot())
    base = os.path.splitext(os.path.basename(args.input_file))[0]

    def groups_at(zoom):
        return group(project(points, zoom).tolist(), LAST_MIN if zoom == LAST_ZOOM else 1)

    for zoom in args.zoom_levels:
        nodes = capsules(points, groups_at(zoom), zoom)
        write_capsules(nodes, zoom, os.path.join(args.output_dir, f'{base}_CAPSULE_Z{zoom}.osm'))
        print(f'Z{zoom}: {len(nodes)} capsules of {len(points)} shelters')
    if args.members:
        nodes = list(tree.getroot().iter('node'))
        members = [i for g in groups_at(LAST_ZOOM) for i in g]
        for i in members:
            ET.SubElement(nodes[i], 'tag', k='ads16in', v='yes')
        tree.write(args.members, encoding='utf-8', xml_declaration=True)
        print(f'Z{LAST_ZOOM}: {len(members)} shelters are in a capsule')


if __name__ == '__main__':
    main()
