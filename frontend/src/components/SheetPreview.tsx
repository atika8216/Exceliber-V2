import { useEffect, useState } from 'react';
import { Loader2, Table2, DollarSign, Calendar, Mail, Percent, Key } from 'lucide-react';
import type { SheetInfo, DetectedTable, SemanticType } from '../stores/appStore';
import { getSheetPreview } from '../api/client';

interface Props {
  jobId: string;
  sheets: SheetInfo[];
  selectedSheet: string | null;
  onSelectSheet: (name: string) => void;
  selectedTable?: DetectedTable | null;
}

const SEMANTIC_ICONS: Record<string, typeof DollarSign> = {
  currency: DollarSign,
  date: Calendar,
  email: Mail,
  percentage: Percent,
  key: Key,
};

function ColumnHeaderIcon({ semanticType }: { semanticType?: SemanticType }) {
  if (!semanticType?.semantic_type) return null;
  const k = semanticType.semantic_type.toLowerCase();
  const Icon = SEMANTIC_ICONS[k];
  if (!Icon) return null;
  return (
    <span className="inline-flex ml-1" title={k}>
      <Icon className="w-3.5 h-3.5" style={{ color: 'var(--color-outline)' }} />
    </span>
  );
}

interface PreviewData {
  sheet_name: string;
  headers: string[];
  rows: Record<string, unknown>[];
  total_rows: number;
}

export default function SheetPreview({
  jobId,
  sheets,
  selectedSheet,
  onSelectSheet,
  selectedTable,
}: Props) {
  const [preview, setPreview] = useState<PreviewData | null>(null);
  const [loading, setLoading] = useState(false);
  const [fetchError, setFetchError] = useState<string | null>(null);

  const activeSheet = selectedSheet || sheets[0]?.name;
  const semanticTypesMap = new Map<string, SemanticType>();
  if (
    selectedTable?.semantic_types &&
    (selectedTable.sheet_name === activeSheet ||
      (selectedTable as { sheet?: string }).sheet === activeSheet)
  ) {
    selectedTable.semantic_types.forEach((st) => semanticTypesMap.set(st.column, st));
  }

  useEffect(() => {
    if (!activeSheet || !jobId) return;

    let cancelled = false;
    setLoading(true);
    setFetchError(null);

    getSheetPreview(jobId, activeSheet)
      .then((data) => {
        if (!cancelled) setPreview(data);
      })
      .catch((err) => {
        if (!cancelled) setFetchError(err.message || 'Failed to load preview');
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => { cancelled = true; };
  }, [jobId, activeSheet]);

  if (!sheets.length) return null;

  return (
    <div className="rounded overflow-hidden" style={{ backgroundColor: 'var(--color-surface-lowest)' }}>
      <div className="flex" style={{ backgroundColor: 'var(--color-surface-low)' }}>
        {sheets.map((sheet) => {
          const isActive = activeSheet === sheet.name;
          return (
            <button
              key={sheet.name}
              type="button"
              onClick={() => onSelectSheet(sheet.name)}
              className={`px-4 py-2.5 text-sm font-medium transition-colors ${
                !isActive ? 'hover:[color:var(--color-on-surface-variant)]' : ''
              }`}
              style={
                isActive
                  ? {
                      backgroundColor: 'var(--color-surface-lowest)',
                      color: 'var(--color-on-surface)',
                      borderBottom: '2px solid var(--color-indigo)',
                    }
                  : {
                      color: 'var(--color-outline)',
                      borderBottom: '2px solid transparent',
                    }
              }
            >
              {sheet.name}
              <span
                className="ml-1.5 text-xs"
                style={{ color: 'var(--color-outline-variant)' }}
              >
                {sheet.row_count}r &times; {sheet.col_count}c
              </span>
            </button>
          );
        })}
      </div>

      {loading && (
        <div className="p-8 flex flex-col items-center gap-2" style={{ color: 'var(--color-outline-variant)' }}>
          <Loader2 className="w-6 h-6 animate-spin" />
          <span className="text-sm">Loading preview&hellip;</span>
        </div>
      )}

      {fetchError && !loading && (
        <div className="p-6 text-center text-sm" style={{ color: 'var(--color-danger)' }}>
          {fetchError}
        </div>
      )}

      {!loading && !fetchError && preview && preview.headers.length > 0 && (
        <>
          <div className="overflow-x-auto max-h-96">
            <table className="w-full text-sm">
              <thead className="sticky top-0 z-10" style={{ backgroundColor: 'var(--color-surface-container)' }}>
                <tr>
                  <th
                    className="px-3 py-2 text-left font-medium w-10"
                    style={{
                      color: 'var(--color-on-surface-variant)',
                      borderBottom: '1px solid var(--color-outline-variant)',
                    }}
                  >
                    #
                  </th>
                  {preview.headers.map((h) => (
                    <th
                      key={h}
                      className="px-3 py-2 text-left font-medium whitespace-nowrap"
                      style={{
                        color: 'var(--color-on-surface-variant)',
                        borderBottom: '1px solid var(--color-outline-variant)',
                      }}
                    >
                      <span className="inline-flex items-center">
                        {h}
                        <ColumnHeaderIcon semanticType={semanticTypesMap.get(h)} />
                      </span>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {preview.rows.map((row, i) => (
                  <tr
                    key={i}
                    className="[&:hover]:bg-[var(--color-surface-low)]"
                    style={{ borderBottom: '1px solid var(--color-outline-variant)' }}
                  >
                    <td className="px-3 py-1.5 text-xs" style={{ color: 'var(--color-outline-variant)' }}>
                      {i + 1}
                    </td>
                    {preview.headers.map((h) => (
                      <td
                        key={h}
                        className="px-3 py-1.5 truncate max-w-52"
                        style={{ color: 'var(--color-on-surface)' }}
                      >
                        {row[h] != null ? String(row[h]) : (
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
          <div
            className="px-4 py-2 flex items-center gap-2 text-xs"
            style={{
              backgroundColor: 'var(--color-surface-low)',
              color: 'var(--color-on-surface-variant)',
            }}
          >
            <Table2 className="w-3.5 h-3.5 shrink-0" />
            Showing {preview.rows.length} of {preview.total_rows} rows
          </div>
        </>
      )}

      {!loading && !fetchError && preview && preview.headers.length === 0 && (
        <div className="p-8 text-center" style={{ color: 'var(--color-outline-variant)' }}>
          This sheet appears to be empty.
        </div>
      )}
    </div>
  );
}
