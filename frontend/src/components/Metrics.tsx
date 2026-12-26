interface Props {
  label: string;
  items: { name: string; value: string }[];
}

export function Metrics({ label, items }: Props) {
  return (
    <dl className="metrics" aria-label={label}>
      {items.map(({ name, value }) => (
        <div key={name}>
          <dt>{name}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  );
}
