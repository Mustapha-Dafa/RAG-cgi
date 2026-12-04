import type { TableBlock } from "../types";

/** A table from the corpus, rendered as a real table (not a code block of pipes). */
export function TableView({
  head,
  rows,
  caption,
}: {
  head: string[][];
  rows: string[][];
  caption?: string;
}) {
  if (!rows.length && !head.length) return null;
  return (
    <div className="my-2 overflow-x-auto rounded border border-slate-200 dark:border-slate-700">
      <table className="w-full border-collapse text-sm">
        {caption && (
          <caption className="px-3 py-2 text-left text-xs text-slate-500 dark:text-slate-400">
            {caption}
          </caption>
        )}
        {head.length > 0 && (
          <thead className="bg-slate-100 dark:bg-slate-800">
            {head.map((row, i) => (
              <tr key={`h${i}`}>
                {row.map((cell, j) => (
                  <th
                    key={j}
                    scope="col"
                    className="border border-slate-200 px-2 py-1 text-left font-semibold dark:border-slate-700"
                  >
                    {cell}
                  </th>
                ))}
              </tr>
            ))}
          </thead>
        )}
        <tbody>
          {rows.map((row, i) => (
            <tr key={i} className={i % 2 ? "bg-slate-50 dark:bg-slate-900" : undefined}>
              {row.map((cell, j) => (
                <td
                  key={j}
                  className="border border-slate-200 px-2 py-1 align-top dark:border-slate-700"
                >
                  {cell}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function TableBlocks({ tables }: { tables: TableBlock[] }) {
  return (
    <>
      {tables.map((table, i) => (
        <TableView
          key={i}
          head={table.head}
          rows={table.rows}
          caption={table.page != null ? `page ${table.page}` : undefined}
        />
      ))}
    </>
  );
}
