/** A look at a file before it is uploaded. The server repeats every check. */

export type FilePreview = { kind: "csv"; columns: string[]; rows: string[][] } | { kind: "parquet" };

/** Split CSV text into rows, honouring quotes. An unfinished last row is dropped. */
export function parseCsv(text: string, delimiter: string, maxRows: number): string[][] {
  const rows: string[][] = [];
  let row: string[] = [];
  let cell = "";
  let quoted = false;
  for (let i = 0; i < text.length && rows.length < maxRows; i++) {
    const c = text[i]!;
    if (quoted) {
      if (c === '"' && text[i + 1] === '"') {
        cell += '"';
        i++;
      } else if (c === '"') quoted = false;
      else cell += c;
    } else if (c === '"' && cell === "") quoted = true;
    else if (c === delimiter) {
      row.push(cell);
      cell = "";
    } else if (c === "\n" || c === "\r") {
      if (c === "\r" && text[i + 1] === "\n") i++;
      row.push(cell);
      if (row.length > 1 || row[0] !== "") rows.push(row);
      row = [];
      cell = "";
    } else cell += c;
  }
  return rows;
}

export const detectDelimiter = (line: string) =>
  [",", ";", "\t", "|"].reduce((best, d) => (line.split(d).length > line.split(best).length ? d : best), ",");

export async function parsePreview(file: File): Promise<FilePreview | { problem: string }> {
  if (file.size === 0) return { problem: `${file.name} is empty.` };
  const extension = file.name.toLowerCase().split(".").pop();
  const head = new Uint8Array(await file.slice(0, 4).arrayBuffer());
  const magic = String.fromCharCode(...head);
  if (extension === "parquet") return magic === "PAR1" ? { kind: "parquet" } : { problem: `${file.name} is not a Parquet file, although its name says so.` };
  if (extension !== "csv") return { problem: `${file.name} has an unsupported type. Choose a .csv or .parquet file.` };
  if (magic === "PAR1" || magic.startsWith("PK") || (head[0] === 0x1f && head[1] === 0x8b)) return { problem: `${file.name} is not a CSV file, although its name says so.` };
  const wide = head[0] === 0xff && head[1] === 0xfe;
  const text = new TextDecoder(wide ? "utf-16le" : "utf-8").decode(await file.slice(0, 65_536).arrayBuffer()).replace(/^\ufeff/, "");
  const ended = file.size <= 65_536 ? `${text}\n` : text;
  const [columns, ...rows] = parseCsv(ended, detectDelimiter(ended.split(/\r?\n/).find((l) => l.trim()) ?? ""), 9);
  if (!columns) return { problem: `${file.name} has no header row.` };
  if (!rows.length) return { problem: `${file.name} has a header but no data rows.` };
  return { kind: "csv", columns, rows };
}
