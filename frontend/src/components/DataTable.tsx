interface Props {
  caption: string;
  headings: string[];
  /** The first cell of each row names it. */
  rows: string[][];
}

export function DataTable({ caption, headings, rows }: Props) {
  return (
    <table>
      <caption>
        <strong>{caption}</strong>
      </caption>
      <thead>
        <tr>
          {headings.map((heading, index) => (
            <th key={index} scope="col">
              {heading}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.map(([name, ...values]) => (
          <tr key={name}>
            <th scope="row">{name}</th>
            {values.map((value, index) => (
              <td key={index}>{value}</td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}
