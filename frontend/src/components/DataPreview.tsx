interface Props {
  data: {
    columns?: string[];
    rows?: Record<string, any>[];
    shape?: [number, number];
    type?: string;
    value?: string;
  } | null;
  title?: string;
}

export default function DataPreview({ data, title }: Props) {
  if (!data) {
    return (
      <div className="rounded-xl p-6 text-center" style={{ backgroundColor: 'var(--color-surface-lowest)' }}>
        <span style={{ color: 'var(--color-outline)' }}>No data to preview</span>
      </div>
    );
  }

  if (data.type === 'error') {
    return (
      <div className="rounded-xl p-4" style={{ backgroundColor: 'var(--color-error-container)' }}>
        <p className="text-sm" style={{ color: 'var(--color-danger)' }}>
          {data.value}
        </p>
      </div>
    );
  }

  if (data.type === 'other') {
    return (
      <div className="rounded-xl p-4" style={{ backgroundColor: 'var(--color-surface-lowest)' }}>
        <pre className="text-sm whitespace-pre-wrap" style={{ color: 'var(--color-on-surface)' }}>
          {data.value}
        </pre>
      </div>
    );
  }

  const columns = data.columns || [];
  const rows = data.rows || [];

  return (
    <div className="rounded-xl overflow-hidden" style={{ backgroundColor: 'var(--color-surface-lowest)' }}>
      {title && (
        <div
          className="px-4 py-2.5 flex items-center justify-between"
          style={{ backgroundColor: 'var(--color-surface-container)' }}
        >
          <span className="text-sm font-medium" style={{ color: 'var(--color-on-surface)' }}>
            {title}
          </span>
          {data.shape && (
            <span className="text-xs" style={{ color: 'var(--color-on-surface-variant)' }}>
              {data.shape[0]} rows &times; {data.shape[1]} columns
            </span>
          )}
        </div>
      )}

      <div className="overflow-x-auto max-h-96 dark-scrollbar">
        <table className="w-full text-sm" style={{ backgroundColor: 'var(--color-surface-lowest)' }}>
          <thead className="sticky top-0" style={{ backgroundColor: 'var(--color-surface-container)' }}>
            <tr>
              <th
                className="px-3 py-2.5 text-left text-xs font-semibold uppercase tracking-widest w-10"
                style={{ letterSpacing: '0.08em', color: 'var(--color-on-surface-variant)' }}
              >
                #
              </th>
              {columns.map((col) => (
                <th
                  key={col}
                  className="px-3 py-2.5 text-left text-xs font-semibold uppercase tracking-widest"
                  style={{ letterSpacing: '0.08em', color: 'var(--color-on-surface-variant)' }}
                >
                  {col}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row, i) => (
              <tr key={i} className="hover:opacity-90" style={{ backgroundColor: 'var(--color-surface-lowest)' }}>
                <td className="px-3 py-2.5 text-xs" style={{ color: 'var(--color-outline)' }}>
                  {i + 1}
                </td>
                {columns.map((col) => (
                  <td
                    key={col}
                    className="px-3 py-2.5 truncate max-w-48"
                    style={{ color: 'var(--color-on-surface)' }}
                  >
                    {row[col] !== null && row[col] !== undefined ? (
                      String(row[col])
                    ) : (
                      <span className="italic" style={{ color: 'var(--color-outline-variant)' }}>
                        null
                      </span>
                    )}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
