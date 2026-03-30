import { useCallback, useState } from 'react';
import { Upload, FileSpreadsheet } from 'lucide-react';

interface Props {
  onUpload: (file: File) => Promise<void>;
  isLoading: boolean;
}

export default function FileUploader({ onUpload, isLoading }: Props) {
  const [isDragging, setIsDragging] = useState(false);

  const handleDrop = useCallback(
    async (e: React.DragEvent) => {
      e.preventDefault();
      setIsDragging(false);
      const file = e.dataTransfer.files[0];
      if (file) await onUpload(file);
    },
    [onUpload]
  );

  const handleFileSelect = useCallback(
    async (e: React.ChangeEvent<HTMLInputElement>) => {
      const file = e.target.files?.[0];
      if (file) await onUpload(file);
    },
    [onUpload]
  );

  return (
    <div
      onDragOver={(e) => { e.preventDefault(); setIsDragging(true); }}
      onDragLeave={() => setIsDragging(false)}
      onDrop={handleDrop}
      className={`relative rounded p-16 text-center transition-all cursor-pointer ${
        isLoading ? 'opacity-60 pointer-events-none' : ''
      }`}
      style={{
        backgroundColor: isDragging ? 'var(--color-surface-high)' : 'var(--color-surface-low)',
      }}
    >
      <input
        type="file"
        accept=".xlsx,.xls,.xlsm,.csv"
        onChange={handleFileSelect}
        className="absolute inset-0 w-full h-full opacity-0 cursor-pointer"
        disabled={isLoading}
      />

      <div className="flex flex-col items-center gap-5">
        {isLoading ? (
          <div
            className="w-2 h-2 rounded-full"
            style={{
              backgroundColor: 'var(--color-indigo)',
              animation: 'pulseIndigo 1s ease-in-out infinite',
            }}
          />
        ) : (
          <Upload className="w-6 h-6" style={{ color: 'var(--color-outline)' }} />
        )}

        <div>
          <p className="text-base font-semibold" style={{ color: 'var(--color-on-surface)' }}>
            {isLoading ? 'Processing...' : 'Drop your Excel file here'}
          </p>
          <p className="text-sm mt-2" style={{ color: 'var(--color-outline)' }}>
            or click to browse
          </p>
        </div>

        <div className="flex items-center gap-6 text-xs" style={{ color: 'var(--color-outline-variant)' }}>
          <span className="flex items-center gap-1.5">
            <FileSpreadsheet className="w-3.5 h-3.5" />
            .xlsx, .xls, .xlsm, .csv
          </span>
          <span>Max 100 MB</span>
        </div>
      </div>
    </div>
  );
}
