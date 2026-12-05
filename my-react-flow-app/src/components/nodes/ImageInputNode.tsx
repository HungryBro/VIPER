// File: src/components/nodes/ImageInputNode.tsx
import { memo, useRef, useState } from 'react';
import { Handle, Position, useReactFlow, type NodeProps } from 'reactflow';
import type { CustomNodeData } from '../../types';
import { useNodeStatus } from '../../hooks/useNodeStatus';
import { uploadImages, abs } from '../../lib/api';
import { listLessonAssets } from '../../lib/learningApi';
import { findOrUploadLessonAsset } from '../../lib/lessonAssetFiles';
import type { LessonAsset } from '../../platform/types';
import { useLessonLabContext } from '../../platform/lessonLabContext';


type Props = NodeProps<CustomNodeData>;

const ImageInputNode = memo(({ id, data, selected }: Props) => {
  const fileRef = useRef<HTMLInputElement | null>(null);
  const { setNodes } = useReactFlow();
  const lessonCtx = useLessonLabContext();
  const [localName, setLocalName] = useState<string>(data?.payload?.name || '');
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string>('');
  const [pickerOpen, setPickerOpen] = useState(false);
  const [pickerLoading, setPickerLoading] = useState(false);
  const [lessonAssets, setLessonAssets] = useState<LessonAsset[]>([]);

  const onPick = () => fileRef.current?.click();

  const readImageSize = (url: string) =>
    new Promise<{ width: number; height: number }>((resolve, reject) => {
      const img = new Image();
      img.onload = () => resolve({ width: img.naturalWidth, height: img.naturalHeight });
      img.onerror = reject;
      img.src = url;
    });

  // ไฟล์ของบท (โหมดเฉลยเท่านั้น): url/path เป็น fileUrl ตรงๆ ไม่มี host (server เปรียบเทียบ string ตรงตัว)
  // แสดงผลเท่านั้นที่ผ่าน abs()
  const applyLessonAsset = async (asset: LessonAsset) => {
    setPickerOpen(false);
    const fileUrl = asset.fileUrl || '';
    const absUrl = (abs(fileUrl) || fileUrl) as string;
    setLocalName(asset.name);
    let dims = { width: 0, height: 0 };
    try {
      dims = await readImageSize(absUrl);
    } catch {
      // Image dimensions are optional; keep the zero-value fallback.
    }
    setNodes(nds => nds.map(n => n.id === id ? {
      ...n,
      data: {
        ...n.data,
        status: 'success',
        payload: {
          ...(n.data?.payload || {}),
          name: asset.name,
          path: fileUrl,
          url: fileUrl,
          result_image_url: absUrl,
          width: dims.width,
          height: dims.height,
          result: { image: fileUrl, preview: absUrl },
        },
        description: `Image uploaded (${dims.width}×${dims.height})`,
      },
    } : n));
  };

  const openPicker = async () => {
    if (!lessonCtx) return;
    setPickerOpen((open) => !open);
    setPickerLoading(true);
    try {
      const assets = await listLessonAssets(lessonCtx.lessonId);
      setLessonAssets(assets.filter((asset) => asset.contentType?.startsWith('image/')));
    } catch {
      setLessonAssets([]);
    } finally {
      setPickerLoading(false);
    }
  };

  const onChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = e.target.files ? Array.from(e.target.files) : [];
    if (!files.length) return;

    setError('');
    setUploading(true);

    setNodes(nds => nds.map(n => n.id === id ? { ...n, data: { ...n.data, status: 'running' } } : n));

    try {
      // โหมดเฉลยของบท: อัปโหลดเป็นไฟล์ของบททันที (storage ของบท) ไม่ผ่าน /api/upload (plan ข้อ 34)
      if (lessonCtx) {
        const asset = await findOrUploadLessonAsset(lessonCtx.lessonId, files[0]);
        await applyLessonAsset(asset);
        return;
      }

      const resp = await uploadImages(files);
      const f = resp.files[0];
      setLocalName(f.name);

      const absUrl = (abs(f.url) || f.url) as string;

      let dims = { width: 0, height: 0 };
      try {
        dims = await readImageSize(absUrl);
      } catch {
        // Image dimensions are optional; keep the zero-value fallback.
      }

      setNodes(nds => nds.map(n => n.id === id ? {
        ...n,
        data: {
          ...n.data,
          status: 'success',
          payload: {
            ...(n.data?.payload || {}),
            name: f.name,
            path: f.path,
            url: absUrl,
            result_image_url: absUrl,
            width: dims.width,
            height: dims.height,
            result: { image: f.path, preview: absUrl },
          },
          description: `Image uploaded (${dims.width}×${dims.height})`
        }
      } : n));
    } catch (err: any) {
      const msg = err?.message || 'Upload failed';
      setError(msg);
      setNodes(nds => nds.map(n => n.id === id ? { ...n, data: { ...n.data, status: 'fault', description: msg } } : n));
    } finally {
      setUploading(false);
      if (fileRef.current) fileRef.current.value = '';
    }
  };

  const rawUrl = data?.payload?.result_image_url || data?.payload?.url;
  const displayUrl = rawUrl ? `${abs(rawUrl)}?t=${Date.now()}` : undefined;

  const isRunning = uploading || data?.status === 'running';
  const { isSuccess, isFault, statusDot } = useNodeStatus(data);


  let borderColor = 'border-teal-500';
  if (selected) borderColor = 'border-teal-400 ring-2 ring-teal-500';
  else if (isRunning) borderColor = 'border-yellow-500 ring-2 ring-yellow-500/50';

  const handleClasses = `w-2 h-2 rounded-full border-2 transition-all duration-300 bg-white border-gray-500`;

  return (
    <div className={`bg-gray-800 border-2 rounded-xl shadow-2xl w-72 text-gray-200 transition-all duration-200 overflow-visible ${borderColor}`}>
      <Handle type="source" position={Position.Right} id="img" className={handleClasses} style={{ top: '50%', transform: 'translateY(-50%)' }} />

      <div className="bg-gray-700 text-center font-bold p-2 text-teal-400 rounded-t-xl">
        {data?.label || 'Image Input'}
      </div>

      <div className="p-4 space-y-3">
        <div className="text-sm text-gray-300">Select an image to upload:</div>

        <div className="flex gap-2">
          {/* ผู้เรียน (แท็บ lesson/preview) อัปโหลดไม่ได้: เลือกได้เฉพาะไฟล์ของบท (plan Q18) */}
          {!(lessonCtx && lessonCtx.mode !== 'answer') && <button
            disabled={uploading}
            onClick={onPick}
            className={['flex-1 rounded-lg px-3 py-2 font-semibold transition-colors text-white', uploading ? 'bg-yellow-600 cursor-wait opacity-80' : 'bg-teal-600 hover:bg-teal-700'].join(' ')}
          >
            {uploading ? 'Uploading...' : 'Choose Image'}
          </button>}
          {lessonCtx && (
            <div className="relative nodrag">
              <button
                type="button"
                onClick={() => void openPicker()}
                className="h-full rounded-lg border border-teal-600 px-3 py-2 text-xs font-semibold text-teal-300 hover:bg-teal-900/40"
              >
                เลือกไฟล์ของบท
              </button>
              {pickerOpen && (
                <div className="nodrag absolute right-0 top-full z-20 mt-1 max-h-56 w-56 overflow-y-auto rounded-md border border-gray-600 bg-gray-900 p-1 shadow-xl">
                  {pickerLoading && <div className="px-2 py-1 text-xs text-gray-400">กำลังโหลด…</div>}
                  {!pickerLoading && lessonAssets.length === 0 && (
                    <div className="px-2 py-1 text-xs text-gray-400">ยังไม่มีไฟล์ของบท</div>
                  )}
                  {lessonAssets.map((asset) => (
                    <button
                      key={asset.id}
                      type="button"
                      onClick={() => void applyLessonAsset(asset)}
                      className="block w-full truncate rounded px-2 py-1.5 text-left text-xs text-gray-200 hover:bg-teal-800/50"
                      title={asset.name}
                    >
                      {asset.name}
                    </button>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>

        <input
          ref={fileRef}
          type="file"
          accept=".jpg,.jpeg,.png,.bmp,.webp,.tif,.tiff"
          onChange={onChange}
          className="hidden"
        />

        {(localName || data?.payload?.name) && (
          <div className="text-xs text-gray-400 break-all">
            File: <span className="text-gray-200">{localName || data?.payload?.name}</span>
          </div>
        )}

        {data?.payload?.width && (
          <div className="text-xs text-gray-400">
            {data.payload.width}×{data.payload.height}px
          </div>
        )}

        {displayUrl && (
          <img
            src={displayUrl}
            alt="preview"
            className="w-full rounded-md border border-gray-700 object-contain max-h-48 bg-gray-900"
            onError={(e) => {
              console.error("Image load failed:", e.currentTarget.src);
              e.currentTarget.style.display = 'none';
            }}
          />
        )}

        {error && <div className="text-xs text-red-400 font-bold">{error}</div>}
      </div>

      <div className="grid grid-cols-4 border-t-2 border-gray-700 px-1 pb-2 pt-1.5 text-xs font-medium">
        <div className="flex flex-col-reverse items-center gap-1 py-1"><span className="text-red-400">start</span><div className={statusDot(data?.status === 'start', 'bg-red-500')} /></div>
        <div className="flex flex-col-reverse items-center gap-1 py-1"><span className="text-cyan-400">running</span><div className={statusDot(isRunning, 'bg-cyan-400 animate-pulse')} /></div>
        <div className="flex flex-col-reverse items-center gap-1 py-1"><span className="text-green-400">success</span><div className={statusDot(isSuccess && !isRunning, 'bg-green-500')} /></div>
        <div className="flex flex-col-reverse items-center gap-1 py-1"><span className="text-yellow-400">fault</span><div className={statusDot(isFault && !uploading, 'bg-yellow-500')} /></div>
      </div>
    </div>
  );
});

export default ImageInputNode;
