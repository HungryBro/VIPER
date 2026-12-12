// File: src/components/nodes/ModelInputNode.tsx
// Q202–Q207: a YOLO model for Detect, Grad-CAM and the Evaluation nodes: a bundled model under models/,
// a .pt the user uploads, or a model file of the lesson. The server opens every supplied .pt safely
// (weights_only) before using it; this node only names it in payload.model_path.
import { memo, useEffect, useRef, useState } from 'react';
import { Handle, Position, useReactFlow, type NodeProps } from 'reactflow';
import type { CustomNodeData } from '../../types';
import { getYOLOModels, uploadImages } from '../../lib/api';
import { listLessonAssets } from '../../lib/learningApi';
import { findOrUploadLessonAsset } from '../../lib/lessonAssetFiles';
import { compactPath } from '../../lib/compactPath';
import type { LessonAsset } from '../../platform/types';
import { useLessonLabContext } from '../../platform/lessonLabContext';

type Props = NodeProps<CustomNodeData>;

const ModelInputNode = memo(({ id, data, selected }: Props) => {
  const fileRef = useRef<HTMLInputElement | null>(null);
  const { setNodes } = useReactFlow();
  const lessonCtx = useLessonLabContext();
  const [bundled, setBundled] = useState<{ path: string; name: string }[]>([]);
  const [lessonModels, setLessonModels] = useState<LessonAsset[]>([]);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState('');
  const modelPath = typeof data?.payload?.model_path === 'string' ? data.payload.model_path : '';
  const lessonId = lessonCtx?.lessonId;

  useEffect(() => {
    const controller = new AbortController();
    getYOLOModels(controller.signal).then((r) => setBundled(r.models || [])).catch(() => setBundled([]));
    return () => controller.abort();
  }, []);

  useEffect(() => {
    if (!lessonId) return;
    // ไฟล์ที่ซ่อนจากผู้เรียนไม่แสดง: ผู้เรียนเปิดไม่ได้ จึงรันเฉลยแล้วผู้เรียนใช้ตามไม่ได้ (Q208)
    listLessonAssets(lessonId)
      .then((assets) => setLessonModels(assets.filter((a) => a.kind === 'model' && a.fileUrl && !a.hiddenFromLearners)))
      .catch(() => setLessonModels([]));
  }, [lessonId]);

  const choose = (path: string, name: string) => {
    setError('');
    setNodes((nds) => nds.map((n) => n.id === id ? {
      ...n,
      data: {
        ...n.data,
        status: path ? 'success' : 'idle',
        description: path ? `Model: ${name}` : undefined,
        payload: { ...(n.data?.payload || {}), model_path: path, name },
      },
    } : n));
  };

  const onUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setError('');
    setUploading(true);
    try {
      // โหมดเฉลย: เก็บเป็นไฟล์ของบทเพื่อให้ผู้เรียนใช้ model เดียวกันได้ (Q214, Q215) ; ที่อื่นใช้ /api/upload
      if (lessonCtx?.mode === 'answer') {
        const asset = await findOrUploadLessonAsset(lessonCtx.lessonId, file);
        if (!asset.fileUrl) throw new Error('Upload failed');
        setLessonModels((current) => current.some((a) => a.id === asset.id) ? current : [...current, asset]);
        choose(asset.fileUrl, asset.name);
      } else {
        const f = (await uploadImages([file])).files[0];
        choose(f.path, f.name);
      }
    } catch (err: any) {
      setError(err?.message || 'Upload failed');
    } finally {
      setUploading(false);
      if (fileRef.current) fileRef.current.value = '';
    }
  };

  const known = bundled.some((m) => m.path === modelPath) || lessonModels.some((a) => a.fileUrl === modelPath);
  const border = selected ? 'border-teal-400 ring-2 ring-teal-500' : uploading ? 'border-yellow-500' : 'border-teal-500';

  return (
    <div className={`w-72 rounded-xl border-2 bg-gray-800 text-gray-200 shadow-2xl ${border}`}>
      <Handle type="source" position={Position.Right} id="model" className="h-3 w-3 border-2 border-gray-400 bg-white" />
      <div className="rounded-t-xl text-center bg-gray-700 p-2 font-bold text-teal-400">
        {data?.label || 'Model Input'}
      </div>
      <div className="space-y-3 p-4">
        <label className="nodrag block">
          <span className="mb-1 block text-[10px] font-bold uppercase tracking-wider text-gray-400">YOLO model</span>
          <select
            value={modelPath}
            onChange={(e) => {
              const option = e.target.selectedOptions[0];
              choose(e.target.value, option?.dataset.name || '');
            }}
            className="w-full rounded border border-gray-600 bg-gray-900 px-2 py-1.5 text-xs text-gray-200"
          >
            <option value="">Choose a model</option>
            {modelPath && !known && <option value={modelPath}>{String(data?.payload?.name || compactPath(modelPath))} (uploaded)</option>}
            <optgroup label="Bundled (models/)">
              {bundled.map((m) => <option key={m.path} value={m.path} data-name={m.name}>{m.name}</option>)}
            </optgroup>
            {lessonModels.length > 0 && (
              <optgroup label="ไฟล์ของบท">
                {lessonModels.map((a) => <option key={a.id} value={a.fileUrl ?? ''} data-name={a.name}>{a.name}</option>)}
              </optgroup>
            )}
          </select>
        </label>
        <button
          type="button"
          disabled={uploading}
          onClick={() => fileRef.current?.click()}
          className="w-full rounded-lg bg-teal-600 px-3 py-2 text-sm font-semibold text-white hover:bg-teal-700 disabled:cursor-wait disabled:opacity-70"
        >
          {uploading ? 'Uploading...' : 'Upload .pt'}
        </button>
        <input ref={fileRef} type="file" accept=".pt" className="hidden" onChange={onUpload} />
        {error && <div className="break-words text-xs text-red-400">{error}</div>}
        {modelPath && <div className="break-all text-xs text-gray-400" title={modelPath}>Model: {String(data?.payload?.name || compactPath(modelPath))}</div>}
      </div>
    </div>
  );
});

export default ModelInputNode;
