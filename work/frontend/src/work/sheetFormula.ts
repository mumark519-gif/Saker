// Spreadsheet formulas, computed live in the browser. The server computes the same values in
// app/services/live_files.py (exports, share pages, what Saker reads); tests/fixtures/sheet_formulas.json keeps them equal.

export type Value = number | string | boolean;
export type SheetData = { name: string; cells: string[][]; widths?: Record<string, number> };

const ERRORS = new Set(["#REF!", "#VALUE!", "#DIV/0!", "#NAME?", "#ERROR!", "#CYCLE!", "#N/A"]);
class FormulaError extends Error { code: string; constructor(code: string) { super(code); this.code = code; } }
const isError = (v: unknown): v is string => typeof v === "string" && ERRORS.has(v);

export function colName(index: number): string {
  let name = ""; let n = index + 1;
  while (n) { const rem = (n - 1) % 26; name = String.fromCharCode(65 + rem) + name; n = Math.floor((n - 1) / 26); }
  return name;
}
export function colIndex(letters: string): number {
  let n = 0;
  for (const ch of letters.toUpperCase()) n = n * 26 + (ch.charCodeAt(0) - 64);
  return n - 1;
}

export function literal(text: string): Value {
  const s = text.trim();
  if (s === "") return "";
  const up = s.toUpperCase();
  if (up === "TRUE" || up === "FALSE") return up === "TRUE";
  const plain = /^-?\d{1,3}(,\d{3})+(\.\d+)?$/.test(s) ? s.replace(/,/g, "") : s;
  if (/^[-+]?(\d+(\.\d*)?|\.\d+)([eE][-+]?\d+)?$/.test(plain)) return Number(plain);
  return text;
}

export function fmt(v: Value): string {
  if (typeof v === "boolean") return v ? "TRUE" : "FALSE";
  if (typeof v === "number") {
    if (!Number.isFinite(v)) return "#DIV/0!";
    if (Number.isInteger(v) && Math.abs(v) < 1e15) return String(v);
    return String(Number(v.toPrecision(10)));
  }
  return v;
}

function toNumber(v: Value): number {
  if (isError(v)) throw new FormulaError(v);
  if (typeof v === "boolean") return v ? 1 : 0;
  if (typeof v === "number") return v;
  if (v === "") return 0;
  const lit = literal(v);
  if (typeof lit === "number") return lit;
  throw new FormulaError("#VALUE!");
}
function toText(v: Value): string {
  if (isError(v)) throw new FormulaError(v);
  return fmt(v);
}

type Arg = Value | Value[][];
const flat = (args: Arg[]): Value[] => args.flatMap(a => (Array.isArray(a) ? a.flat() : [a]));
function numbers(args: Arg[]): number[] {
  const out: number[] = [];
  for (const a of args) {
    if (Array.isArray(a)) {
      for (const v of a.flat()) { if (isError(v)) throw new FormulaError(v); if (typeof v === "number") out.push(v); }
    } else out.push(toNumber(a));
  }
  return out;
}
const truthy = (v: Value) => (typeof v === "boolean" ? v : Boolean(toNumber(v)));
const roundHalfUp = (x: number, d: number) => { const q = 10 ** d; return (Math.floor(Math.abs(x) * q + 0.5) / q) * (x >= 0 ? 1 : -1); };

const FUNCTIONS: Record<string, (a: Arg[]) => Value> = {
  SUM: a => numbers(a).reduce((s, n) => s + n, 0),
  AVERAGE: a => { const n = numbers(a); if (!n.length) throw new FormulaError("#DIV/0!"); return n.reduce((s, x) => s + x, 0) / n.length; },
  MIN: a => { const n = numbers(a); return n.length ? Math.min(...n) : 0; },
  MAX: a => { const n = numbers(a); return n.length ? Math.max(...n) : 0; },
  COUNT: a => flat(a).filter(v => typeof v === "number").length,
  COUNTA: a => flat(a).filter(v => v !== "").length,
  ROUND: a => roundHalfUp(toNumber(a[0] as Value), a.length > 1 ? Math.trunc(toNumber(a[1] as Value)) : 0),
  ABS: a => Math.abs(toNumber(a[0] as Value)),
  AND: a => flat(a).every(truthy),
  OR: a => flat(a).some(truthy),
  NOT: a => !truthy(a[0] as Value),
  CONCAT: a => flat(a).map(toText).join(""),
  LEN: a => toText(a[0] as Value).length,
  UPPER: a => toText(a[0] as Value).toUpperCase(),
  LOWER: a => toText(a[0] as Value).toLowerCase(),
};
const NO_ARGS_OK = new Set(["SUM", "COUNT", "COUNTA", "CONCAT", "MIN", "MAX", "AND", "OR"]);

type Tok = [kind: "num" | "str" | "ref" | "name" | "op", text: string];
const TOKEN = /\s*(?:(\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)|("(?:[^"]|"")*")|((?:[A-Za-z0-9_]+!)?\$?[A-Za-z]{1,3}\$?\d+(?::\$?[A-Za-z]{1,3}\$?\d+)?)|([A-Za-z_][A-Za-z0-9_.]*)|(<>|<=|>=|[-+*/^&=<>(),:%]))/y;

function tokens(text: string): Tok[] {
  const out: Tok[] = [];
  let pos = 0;
  while (pos < text.length) {
    if (text.slice(pos).trim() === "") break;
    TOKEN.lastIndex = pos;
    const m = TOKEN.exec(text);
    if (!m || m.index !== pos || TOKEN.lastIndex === pos) throw new FormulaError("#ERROR!");
    const kinds = ["num", "str", "ref", "name", "op"] as const;
    const i = [1, 2, 3, 4, 5].find(g => m[g] !== undefined)!;
    out.push([kinds[i - 1], m[i]]);
    pos = TOKEN.lastIndex;
  }
  return out;
}

function cellOf(text: string): [number, number] {
  const m = /^([A-Za-z]{1,3})(\d+)$/.exec(text);
  if (!m || Number(m[2]) < 1) throw new FormulaError("#REF!");
  return [Number(m[2]) - 1, colIndex(m[1])];
}

function compare(op: string, a: Value, b: Value): boolean {
  let x: number | string; let y: number | string;
  if (typeof a === "string" && typeof b === "string") { x = a.toLowerCase(); y = b.toLowerCase(); }
  else if (typeof a === "string" || typeof b === "string") {
    if (op === "=") return false;
    if (op === "<>") return true;
    x = toText(a).toLowerCase(); y = toText(b).toLowerCase();
  } else { x = toNumber(a); y = toNumber(b); }
  switch (op) { case "=": return x === y; case "<>": return x !== y; case "<": return x < y; case ">": return x > y; case "<=": return x <= y; default: return x >= y; }
}

export class Book {
  private sheets = new Map<string, string[][]>();
  private cache = new Map<string, Value>();
  private busy = new Set<string>();
  constructor(data: SheetData[]) { for (const s of data) this.sheets.set(s.name.toLowerCase(), s.cells); }

  raw(sheet: string, r: number, c: number): string {
    const cells = this.sheets.get(sheet);
    if (!cells) throw new FormulaError("#REF!");
    return cells[r]?.[c] ?? "";
  }

  value(sheet: string, r: number, c: number): Value {
    const key = `${sheet}\u0000${r}\u0000${c}`;
    const hit = this.cache.get(key);
    if (hit !== undefined) return hit;
    if (this.busy.has(key)) throw new FormulaError("#CYCLE!");
    this.busy.add(key);
    let result: Value;
    try { result = this.compute(sheet, this.raw(sheet, r, c)); }
    catch (e) { result = e instanceof FormulaError ? e.code : e instanceof RangeError ? "#CYCLE!" : "#ERROR!"; }
    finally { this.busy.delete(key); }
    if (typeof result === "number" && !Number.isFinite(result)) result = "#DIV/0!";
    this.cache.set(key, result);
    return result;
  }

  private compute(sheet: string, text: string): Value {
    if (!text.startsWith("=")) return literal(text);
    const p = new Parser(this, sheet, tokens(text.slice(1)));
    let result = p.expr();
    if (p.pos !== p.toks.length) throw new FormulaError("#ERROR!");
    if (Array.isArray(result)) result = result[0]?.[0] ?? "";
    if (isError(result)) throw new FormulaError(result);
    return result;
  }

  has(sheet: string) { return this.sheets.has(sheet); }

  /** Shown text of every cell of one sheet. */
  grid(name: string): string[][] {
    const sheet = name.toLowerCase();
    return (this.sheets.get(sheet) ?? []).map((row, r) => row.map((_, c) => fmt(this.value(sheet, r, c))));
  }
}

class Parser {
  pos = 0;
  private book: Book; private sheet: string; toks: Tok[];
  constructor(book: Book, sheet: string, toks: Tok[]) { this.book = book; this.sheet = sheet; this.toks = toks; }
  private peek(): Tok | undefined { return this.toks[this.pos]; }
  private isOp(...ops: string[]) { const t = this.peek(); return !!t && t[0] === "op" && ops.includes(t[1]); }
  private take(op?: string): Tok {
    const t = this.peek();
    if (!t || (op !== undefined && t[1] !== op)) throw new FormulaError("#ERROR!");
    this.pos++;
    return t;
  }
  private scalar(v: Arg): Value {
    if (Array.isArray(v)) throw new FormulaError("#VALUE!");
    if (isError(v)) throw new FormulaError(v);
    return v;
  }

  expr(): Arg {
    let left = this.concat();
    while (this.isOp("=", "<>", "<", ">", "<=", ">=")) {
      const op = this.take()[1];
      left = compare(op, this.scalar(left), this.scalar(this.concat()));
    }
    return left;
  }
  private concat(): Arg {
    let left = this.add();
    while (this.isOp("&")) { this.take(); left = toText(this.scalar(left)) + toText(this.scalar(this.add())); }
    return left;
  }
  private add(): Arg {
    let left = this.mul();
    while (this.isOp("+", "-")) {
      const op = this.take()[1];
      const a = toNumber(this.scalar(left)); const b = toNumber(this.scalar(this.mul()));
      left = op === "+" ? a + b : a - b;
    }
    return left;
  }
  private mul(): Arg {
    let left = this.power();
    while (this.isOp("*", "/")) {
      const op = this.take()[1];
      const a = toNumber(this.scalar(left)); const b = toNumber(this.scalar(this.power()));
      if (op === "/" && b === 0) throw new FormulaError("#DIV/0!");
      left = op === "*" ? a * b : a / b;
    }
    return left;
  }
  private power(): Arg {
    let left = this.unary();
    while (this.isOp("^")) { this.take(); left = toNumber(this.scalar(left)) ** toNumber(this.scalar(this.unary())); }
    return left;
  }
  private unary(): Arg {
    if (this.isOp("-", "+")) {
      const op = this.take()[1];
      const v = toNumber(this.scalar(this.unary()));
      return op === "-" ? -v : v;
    }
    let v = this.atom();
    if (this.isOp("%")) { this.take(); v = toNumber(this.scalar(v)) / 100; }
    return v;
  }
  private atom(): Arg {
    const [kind, text] = this.take();
    if (kind === "num") return Number(text);
    if (kind === "str") return text.slice(1, -1).replace(/""/g, '"');
    if (kind === "ref") return this.ref(text);
    if (kind === "name") {
      const up = text.toUpperCase();
      if ((up === "TRUE" || up === "FALSE") && !this.isOp("(")) return up === "TRUE";
      this.take("(");
      if (up === "IF") return this.ifCall();
      const args: Arg[] = [];
      if (!this.isOp(")")) {
        args.push(this.expr());
        while (this.isOp(",")) { this.take(); args.push(this.expr()); }
      }
      this.take(")");
      const fn = FUNCTIONS[up];
      if (!fn) throw new FormulaError("#NAME?");
      if (!args.length && !NO_ARGS_OK.has(up)) throw new FormulaError("#VALUE!");
      return fn(args);
    }
    if (kind === "op" && text === "(") { const v = this.expr(); this.take(")"); return v; }
    throw new FormulaError("#ERROR!");
  }
  private ifCall(): Arg {
    const cond = this.expr();
    let then: Arg = false; let otherwise: Arg = false;
    if (this.isOp(",")) { this.take(); then = this.expr(); if (this.isOp(",")) { this.take(); otherwise = this.expr(); } }
    this.take(")");
    return truthy(this.scalar(cond)) ? then : otherwise;
  }
  private ref(text: string): Arg {
    let sheet = this.sheet;
    if (text.includes("!")) {
      const [name, rest] = text.split("!");
      sheet = name.toLowerCase();
      if (!this.book.has(sheet)) throw new FormulaError("#REF!");
      text = rest;
    }
    text = text.replace(/\$/g, "");
    if (text.includes(":")) {
      const [a, b] = text.split(":");
      const [r1a, c1a] = cellOf(a); const [r2a, c2a] = cellOf(b);
      const r1 = Math.min(r1a, r2a), r2 = Math.max(r1a, r2a), c1 = Math.min(c1a, c2a), c2 = Math.max(c1a, c2a);
      if ((r2 - r1 + 1) * (c2 - c1 + 1) > 100_000) throw new FormulaError("#REF!");
      const out: Value[][] = [];
      for (let r = r1; r <= r2; r++) { const row: Value[] = []; for (let c = c1; c <= c2; c++) row.push(this.book.value(sheet, r, c)); out.push(row); }
      return out;
    }
    const [r, c] = cellOf(text);
    return this.book.value(sheet, r, c);
  }
}

/** Shown values for every sheet: { name: rows of display text }. */
export function computeAll(sheets: SheetData[]): Record<string, string[][]> {
  const book = new Book(sheets);
  return Object.fromEntries(sheets.map(s => [s.name, book.grid(s.name)]));
}
