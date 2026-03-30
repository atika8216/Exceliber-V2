import { useCallback, useState } from 'react';
import { useAppStore } from '../stores/appStore';
import { useTransformStore } from '../stores/transformStore';
import {
  uploadFile,
  generateTransformCode,
  executeCode,
  validateCode,
  explainCode,
  refineCode,
  exportAsExcel,
} from '../api/client';
import FileUploader from '../components/FileUploader';
import PromptBar from '../components/PromptBar';
import CodeEditor from '../components/CodeEditor';
import DataPreview from '../components/DataPreview';
import IntelligenceTrace from '../components/IntelligenceTrace';
import { Download, Loader2 } from 'lucide-react';

export default function CombineTransform() {
  const {
    isLoading,
    error,
    addJob,
    setLoading,
    setError,
  } = useAppStore();
  const {
    code,
    output,
    isExecuting,
    explanation,
    isExplaining,
    executionError,
    errorLine,
    setCode,
    setOutput,
    setExecuting,
    setExecutionError,
    setErrorLine,
    setExplanation,
    setExplaining,
  } = useTransformStore();
  const [uploadedFiles, setUploadedFiles] = useState<{ id: string; name: string }[]>([]);
  const [isGenerating, setIsGenerating] = useState(false);
  const [feedback, setFeedback] = useState('');
  const [isRefining, setIsRefining] = useState(false);
  const [isExporting, setIsExporting] = useState(false);

  const handleUpload = useCallback(async (file: File) => {
    setLoading(true);
    try {
      const job = await uploadFile(file);
      addJob(job as any);
      setUploadedFiles((prev) => [...prev, { id: job.id, name: job.filename }]);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, [addJob, setLoading, setError]);

  const handleGenerateCode = useCallback(async (prompt: string) => {
    setIsGenerating(true);
    try {
      const fileInfo = uploadedFiles.map((f, i) => ({
        variable: `df_${i}`,
        filename: f.name,
        job_id: f.id,
      }));
      const result: any = await generateTransformCode(prompt, fileInfo);
      setCode(result.code || '');
    } catch (err: any) {
      setError(err.message);
    } finally {
      setIsGenerating(false);
    }
  }, [uploadedFiles, setCode, setError]);

  const handleExecute = useCallback(async () => {
    setExecutionError(null);
    setErrorLine(null);
    setExplanation(null);

    const validation = await validateCode(code);
    if (!validation.valid) {
      setExecutionError(validation.error || 'Code validation failed');
      setOutput(null);
      return;
    }

    setExecuting(true);
    try {
      const jobIds = uploadedFiles.map((f) => f.id);
      const result: any = await executeCode(code, jobIds);
      if (result.success) {
        setOutput(result.output);
        setExecutionError(null);
        setErrorLine(null);
      } else {
        setExecutionError(result.error);
        setOutput(null);
        setErrorLine(result.error_line ?? null);
      }
    } catch (err: any) {
      setExecutionError(err.message);
      setOutput(null);
    } finally {
      setExecuting(false);
    }
  }, [code, uploadedFiles, setExecuting, setOutput, setExecutionError, setErrorLine, setExplanation]);

  const handleExplain = useCallback(async () => {
    setExplaining(true);
    setExplanation(null);
    try {
      const result: any = await explainCode(code);
      setExplanation(result.explanation || '');
    } catch (err: any) {
      setError(err.message);
    } finally {
      setExplaining(false);
    }
  }, [code, setExplanation, setExplaining, setError]);

  const handleRefine = useCallback(async () => {
    if (!feedback.trim()) return;
    setIsRefining(true);
    try {
      const result: any = await refineCode(code, feedback);
      setCode(result.code || '');
      setFeedback('');
    } catch (err: any) {
      setError(err.message);
    } finally {
      setIsRefining(false);
    }
  }, [code, feedback, setCode, setError]);

  const handleExportExcel = useCallback(async () => {
    setIsExporting(true);
    try {
      const jobIds = uploadedFiles.map((f) => f.id);
      const result: any = await exportAsExcel(code, jobIds);
      if (result.success && result.download_url) {
        window.open(`${window.location.origin}${result.download_url}`, '_blank');
      } else {
        setError(result.error || 'Export failed');
      }
    } catch (err: any) {
      setError(err.message);
    } finally {
      setIsExporting(false);
    }
  }, [code, uploadedFiles, setError]);

  return (
    <div className="space-y-12">
      <IntelligenceTrace active={isLoading || isGenerating || isExecuting} />

      <div>
        <h2 className="text-2xl font-semibold" style={{ color: 'var(--color-on-surface)', letterSpacing: '-0.02em' }}>
          Combine & Transform
        </h2>
        <p className="text-sm mt-1" style={{ color: 'var(--color-outline)' }}>
          Upload Excel files, describe your transformation, and let AI generate the code.
        </p>
      </div>

      {error && (
        <div
          className="rounded-xl px-4 py-3 text-sm"
          style={{ color: 'var(--color-danger)', backgroundColor: 'var(--color-error-container)' }}
        >
          {error}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-1 space-y-4">
          <h3
            className="text-sm font-semibold uppercase tracking-wider"
            style={{ color: 'var(--color-on-surface-variant)' }}
          >
            Source Files
          </h3>
          <FileUploader onUpload={handleUpload} isLoading={isLoading} />

          {uploadedFiles.length > 0 && (
            <div className="space-y-2">
              {uploadedFiles.map((f, i) => (
                <div
                  key={f.id}
                  className="flex items-center gap-2 rounded-lg px-3 py-2"
                  style={{ backgroundColor: 'var(--color-surface-low)' }}
                >
                  <span
                    className="text-xs font-mono px-1.5 py-0.5 rounded"
                    style={{ backgroundColor: 'var(--color-surface-container)', color: 'var(--color-on-surface-variant)' }}
                  >
                    df_{i}
                  </span>
                  <span className="text-sm truncate" style={{ color: 'var(--color-on-surface)' }}>
                    {f.name}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="lg:col-span-2 space-y-4">
          <PromptBar
            onSubmit={handleGenerateCode}
            isLoading={isGenerating}
            placeholder="e.g., Merge df_0 and df_1 on 'id' column, then pivot by region..."
          />

          {code && (
            <CodeEditor
              code={code}
              onChange={setCode}
              onExecute={handleExecute}
              onExplain={handleExplain}
              isExecuting={isExecuting}
              isExplaining={isExplaining}
              output={output}
              explanation={explanation}
              executionError={executionError}
              errorLine={errorLine}
            />
          )}

          {code && (
            <div className="flex items-end gap-2">
              <div className="flex-1">
                <label className="block text-xs font-medium mb-1" style={{ color: 'var(--color-on-surface-variant)' }}>
                  Anything to change?
                </label>
                <input
                  type="text"
                  value={feedback}
                  onChange={(e) => setFeedback(e.target.value)}
                  placeholder="e.g., Add a total row, rename columns..."
                  className="w-full px-3 py-2 text-sm rounded-lg outline-none transition-shadow focus:ring-2 focus:ring-[color:var(--color-indigo)]"
                  style={{
                    color: 'var(--color-on-surface)',
                    backgroundColor: 'var(--color-surface-lowest)',
                    borderWidth: '1px',
                    borderStyle: 'solid',
                    borderColor: 'var(--color-outline-variant)',
                  }}
                />
              </div>
              <button
                onClick={handleRefine}
                disabled={isRefining || !feedback.trim()}
                className="flex items-center gap-1.5 px-4 py-2 text-sm font-medium rounded-lg transition-colors disabled:opacity-50 disabled:cursor-not-allowed hover:opacity-90"
                style={{
                  color: 'var(--color-on-surface-variant)',
                  backgroundColor: 'var(--color-surface-high)',
                }}
              >
                {isRefining ? <Loader2 className="w-4 h-4 animate-spin" /> : null}
                Refine
              </button>
            </div>
          )}

          {output && (
            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-sm font-medium" style={{ color: 'var(--color-on-surface)' }}>
                  Transform Result
                </span>
                <button
                  onClick={handleExportExcel}
                  disabled={isExporting || output?.type !== 'dataframe'}
                  className="flex items-center gap-1.5 px-3 py-1.5 text-sm font-medium rounded-lg text-white transition-opacity hover:opacity-90 disabled:opacity-50 disabled:cursor-not-allowed"
                  style={{ backgroundColor: 'var(--color-indigo)' }}
                >
                  {isExporting ? (
                    <Loader2 className="w-4 h-4 animate-spin" />
                  ) : (
                    <Download className="w-4 h-4" />
                  )}
                  Export as Excel
                </button>
              </div>
              <DataPreview data={output} title="" />
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
