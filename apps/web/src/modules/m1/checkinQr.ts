// QR Model 2, byte mode, level L. Keep the signed-in room URL on this device.
// Block sizes and alignment centres: https://www.thonky.com/qr-code-tutorial/error-correction-table
// https://www.thonky.com/qr-code-tutorial/alignment-pattern-locations
const small = { size: 37, centres: [6, 30], countBits: 8, blocks: [108], parity: 26 };
const large = { size: 57, centres: [6, 28, 50], countBits: 16, blocks: [68, 68, 69, 69], parity: 18 };
type Grid = number[][];

function multiply(a: number, b: number): number {
  let product = 0;
  while (b) {
    if (b & 1) product ^= a;
    a = (a << 1) ^ ((a & 128) ? 0x11d : 0);
    b >>>= 1;
  }
  return product;
}

// Reed–Solomon parity is the remainder of the padded block divided by
// (x + 1)(x + α)…(x + α^(degree-1)) in GF(256).
function parity(block: number[], degree: number): number[] {
  let generator = [1];
  let root = 1;
  for (let k = 0; k < degree; k++) {
    generator = [...generator, 0].map((v, i) => v ^ multiply(generator[i - 1] ?? 0, root));
    root = multiply(root, 2);
  }
  const work = block.concat(Array(degree).fill(0));
  for (let i = 0; i < block.length; i++) {
    const lead = work[i]!;
    generator.forEach((v, j) => { work[i + j] = work[i + j]! ^ multiply(lead, v); });
  }
  return work.slice(block.length);
}

function encode(bytes: Uint8Array, spec: typeof small): number[] {
  // Four mode bits and a four-bit terminator leave an integral number of bytes.
  const header = '0100' + bytes.length.toString(2).padStart(spec.countBits, '0');
  const bits = header + Array.from(bytes, b => b.toString(2).padStart(8, '0')).join('') + '0000';
  const data = bits.match(/.{8}/g)!.map(chunk => parseInt(chunk, 2));
  const capacity = spec.blocks.reduce((total, length) => total + length, 0);
  for (let i = 0; data.length < capacity; i++) data.push(i % 2 ? 0x11 : 0xec);

  const blocks = spec.blocks.map(length => data.splice(0, length));
  const words: number[] = [];
  for (const group of [blocks, blocks.map(block => parity(block, spec.parity))]) {
    const longest = Math.max(...group.map(block => block.length));
    for (let i = 0; i < longest; i++) {
      for (const block of group) if (i < block.length) words.push(block[i]!);
    }
  }
  return words;
}

function frame(spec: typeof small, mask: number): Grid {
  const n = spec.size;
  const grid: Grid = Array.from({ length: n }, () => Array(n).fill(-1));
  function mark(x: number, y: number, bit: number) {
    if (x >= 0 && y >= 0 && x < n && y < n) grid[y]![x] = bit;
  }
  for (let i = 0; i < n; i++) {
    mark(i, 6, 1 - i % 2);
    mark(6, i, 1 - i % 2);
  }
  function square(x: number, y: number, rings: number[]) {
    const radius = rings.length - 1;
    for (let dx = -radius; dx <= radius; dx++) {
      for (let dy = -radius; dy <= radius; dy++) {
        mark(x + dx, y + dy, rings[Math.max(Math.abs(dx), Math.abs(dy))]!);
      }
    }
  }
  const finder = [1, 1, 0, 1, 0];
  square(3, 3, finder);
  square(n - 4, 3, finder);
  square(3, n - 4, finder);
  for (const x of spec.centres) for (const y of spec.centres) {
    if (x === 6 && (y === 6 || y === n - 7) || y === 6 && x === n - 7) continue;
    square(x, y, [1, 0, 1]);
  }
  // Only version 10 in this pair needs explicit version information.
  if (spec === large) {
    for (let i = 0; i < 18; i++) {
      const bit = (0b001010010011010011 >> i) & 1;
      const x = n - 11 + i % 3;
      const y = Math.floor(i / 3);
      mark(x, y, bit);
      mark(y, x, bit);
    }
  }
  // BCH(15,5) for level L (01) and the three-bit mask number.
  const format = (8 | mask) << 10;
  let remainder = format;
  for (let i = 14; i >= 10; i--) {
    if (remainder & (1 << i)) remainder ^= 0x537 << (i - 10);
  }
  const info = format ^ remainder ^ 0x5412;
  const axis = [0, 1, 2, 3, 4, 5, 7, 8, 7, 5, 4, 3, 2, 1, 0];
  axis.forEach((pos, i) => {
    const bit = (info >> i) & 1;
    if (i < 8) {
      mark(8, pos, bit);
      mark(n - 1 - i, 8, bit);
    } else {
      mark(pos, 8, bit);
      mark(8, n - 15 + i, bit);
    }
  });
  mark(8, n - 8, 1);
  return grid;
}

const masks: ((x: number, y: number) => number)[] = [
  (x, y) => (x + y) % 2,
  (_, y) => y % 2,
  x => x % 3,
  (x, y) => (x + y) % 3,
  (x, y) => (Math.floor(y / 2) + Math.floor(x / 3)) % 2,
  (x, y) => x * y % 2 + x * y % 3,
  (x, y) => (x * y % 2 + x * y % 3) % 2,
  (x, y) => ((x + y) % 2 + x * y % 3) % 2,
];

function fill(grid: Grid, words: number[], mask: number): void {
  const n = grid.length;
  let index = 0;
  let up = true;
  // Walk in pairs of columns, skipping the timing column and function modules.
  for (let right = n - 1; right > 0; right -= 2) {
    if (right === 6) right--;
    for (let step = 0; step < n; step++) {
      const y = up ? n - 1 - step : step;
      for (let x = right; x >= right - 1; x--) {
        if (grid[y]![x] !== -1) continue;
        const bit = ((words[index >> 3] ?? 0) >> (7 - index % 8)) & 1;
        grid[y]![x] = bit ^ Number(masks[mask]!(x, y) === 0);
        index++;
      }
    }
    up = !up;
  }
}

function penalty(grid: Grid): number {
  const n = grid.length;
  let dark = 0;
  let score = 0;
  function line(s: string) {
    for (const match of s.matchAll(/0{5,}|1{5,}/g)) score += match[0].length - 2;
    for (const _ of s.matchAll(/(?=10111010000|00001011101)/g)) score += 40;
  }
  grid.forEach((row, y) => {
    line(row.join(''));
    line(grid.map(r => r[y]).join(''));
    row.forEach((bit, x) => {
      dark += bit;
      if (x && y && row[x - 1] === bit && grid[y - 1]![x] === bit && grid[y - 1]![x - 1] === bit) score += 3;
    });
  });
  return score + 10 * Math.floor(Math.abs(20 * dark / (n * n) - 10));
}

export function checkinQr(url: string): { size: number; path: string } | null {
  const bytes = new TextEncoder().encode(url);
  if (!bytes.length || bytes.length > 271) return null;
  const spec = bytes.length <= 106 ? small : large;
  const words = encode(bytes, spec);
  let best: Grid = [];
  let minimum = Infinity;
  for (let mask = 0; mask < masks.length; mask++) {
    const grid = frame(spec, mask);
    fill(grid, words, mask);
    const cost = penalty(grid);
    if (cost < minimum) {
      minimum = cost;
      best = grid;
    }
  }
  // Horizontal runs share one edge. Leave a four-module white border on each side.
  let path = '';
  best.forEach((row, y) => {
    for (const run of row.join('').matchAll(/1+/g)) {
      const width = run[0].length;
      path += `M${run.index! + 4} ${y + 4}h${width}v1h-${width}z`;
    }
  });
  return { size: spec.size + 8, path };
}
