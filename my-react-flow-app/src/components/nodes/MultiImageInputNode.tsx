import { memo, useRef, useState, type ChangeEvent } from 'react';
import { Handle, Position, type NodeProps, useReactFlow } from 'reactflow';
import type { CustomNodeData } from '../../types';
import { abs, uploadImages } from '../../lib/api';
import { listLessonAssets } from '../../lib/learningApi';
import { findOrUploadLessonAsset } from '../../lib/lessonAssetFiles';
import type { LessonAsset } from '../../platform/types';
import { useLessonLabContext } from '../../platform/lessonLabContext';
import { useNodeStatus } from '../../hooks/useNodeStatus';

// จำนวนไฟล์ต่อคำขอ /api/upload (server จำกัด 200 ไฟล์และ 1 GB ต่อคำขอ)
const UPLOAD_BATCH_SIZE = 100;

type DatasetImage = {
  name: string;
  path: string;
  url: string;
  width: number;
  height: number;
};

const MultiImageInputNode = memo(({ id, data, selected }: NodeProps<CustomNodeData>) => {
  const { setNodes } = useReactFlow();
  const lessonCtx = useLessonLabContext();
  const fileRef = useRef<HTMLInputElement | null>(null);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState('');
  const [pickerOpen, setPickerOpen] = useState(false);
  const [pickerLoading, setPickerLoading] = useState(false);
  const [lessonAssets, setLessonAssets] = useState<LessonAsset[]>([]);
  const images = (Array.isArray(data?.payload?.dataset_images) ? data.payload.dataset_images : []) as DatasetImage[];
  // แก้รายการภาพได้: Lab ปกติและโหมดเฉลย ; ผู้เรียน (แท็บ lesson/preview) แก้ไม่ได้
  const canEdit = !(lessonCtx && lessonCtx.mode !== 'answer');
  const { statusDot } = useNodeStatus(data);
  const isRunning = uploading || data?.status === 'running';
  const isFault = !uploading && data?.status === 'fault';
  // สถานะถูกรีเซ็ตเป็น idle ตอนสลับแท็บ ภาพที่อัปโหลดแล้วยังพร้อมใช้ จึงนับเป็น success ด้วย
  const isSuccess = !isRunning && !isFault && data?.status !== 'start' && (data?.status === 'success' || images.length > 0);

  const measure = (url: string) =>
    new Promise<{ width: number; height: number }>((resolve) => {
      const image = new Image();
      image.onload = () => resolve({ width: image.naturalWidth, height: image.naturalHeight });
      image.onerror = () => resolve({ width: 0, height: 0 });
      image.src = url;
    });

  const appendImages = (added: DatasetImage[]) => {
    setNodes((nodes) => nodes.map((node) => node.id === id ? {
      ...node,
      data: {
        ...node.data,
        status: 'success',
        description: `${images.length + added.length} image(s) ready`,
        payload: { ...(node.data.payload || {}), dataset_images: [...images, ...added] },
      },
    } : node));
  };

  const setImages = (next: DatasetImage[], description: string) => {
    setNodes((nodes) => nodes.map((node) => node.id === id ? {
      ...node,
      data: {
        ...node.data,
        status: next.length ? 'success' : 'idle',
        description,
        payload: { ...(node.data.payload || {}), dataset_images: next },
      },
    } : node));
  };

  // เอาออกจากโหนดอย่างเดียว ไฟล์ของบทยังอยู่ (ถังขยะเป็นงาน T12)
  const removeImage = (index: number) => {
    const next = images.filter((_, i) => i !== index);
    setError('');
    setImages(next, next.length ? `${next.length} image(s) ready` : '');
  };

  // ไฟล์ของบท (โหมดเฉลยเท่านั้น): url/path เป็น fileUrl ตรงๆ ไม่มี host เหมือน ImageInputNode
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

  const addLessonAsset = async (asset: LessonAsset) => {
    const fileUrl = asset.fileUrl || '';
    const dimensions = await measure((abs(fileUrl) || fileUrl) as string);
    appendImages([{ name: asset.name, path: fileUrl, url: fileUrl, ...dimensions }]);
  };

  const onUpload = async (event: ChangeEvent<HTMLInputElement>) => {
    const files = event.target.files ? Array.from(event.target.files) : [];
    if (!files.length) return;
    setUploading(true);
    setError('');
    try {
      if (lessonCtx) {
        // โหมดเฉลยของบท: อัปโหลดเป็นไฟล์ของบททีละไฟล์ (storage ของบท) ไม่ผ่าน /api/upload (plan ข้อ 34)
        // แทนที่ภาพเดิมเหมือน Lab ปกติ ; ต่อท้ายใช้ "เลือกไฟล์ของบท"
        const added: DatasetImage[] = [];
        for (const file of files) {
          const asset = await findOrUploadLessonAsset(lessonCtx.lessonId, file);
          const fileUrl = asset.fileUrl || '';
          const dimensions = await measure((abs(fileUrl) || fileUrl) as string);
          added.push({ name: asset.name, path: fileUrl, url: fileUrl, ...dimensions });
        }
        setImages(added, `${added.length} image(s) ready`);
        return;
      }

      // server รับไม่เกิน 200 ไฟล์ต่อคำขอ (F3) ชุดภาพ YOLO อาจมากกว่านั้น จึงส่งทีละ UPLOAD_BATCH_SIZE
      // ไฟล์ตามลำดับ แล้วต่อผลตามลำดับเดิม ชุดใดล้มให้หยุดและแจ้งบนโหนดว่าเป็นชุดไหน (ภาพเดิมของโหนดไม่ถูกแทน)
      const responseFiles: any[] = [];
      const batchCount = Math.ceil(files.length / UPLOAD_BATCH_SIZE);
      for (let batch = 0; batch < batchCount; batch += 1) {
        const start = batch * UPLOAD_BATCH_SIZE;
        const chunk = files.slice(start, start + UPLOAD_BATCH_SIZE);
        try {
          const response = await uploadImages(chunk);
          responseFiles.push(...response.files);
        } catch (cause: any) {
          const detail = cause?.message || 'Upload failed';
          throw new Error(
            batchCount > 1
              ? `Upload batch ${batch + 1}/${batchCount} (images ${start + 1}–${start + chunk.length}) failed: ${detail}`
              : detail,
          );
        }
      }
      const uploaded = await Promise.all(responseFiles.map(async (file: any) => {
        const url = (abs(file.url) || file.url) as string;
        const dimensions = await measure(url);
        return { name: file.name, path: file.path, url, ...dimensions };
      }));
      setImages(uploaded, `${uploaded.length} image(s) uploaded`);
    } catch (cause: any) {
      const message = cause?.message || 'Could not upload images.';
      setError(message);
      setNodes((nodes) => nodes.map((node) => node.id === id ? { ...node, data: { ...node.data, status: 'fault', description: message } } : node));
    } finally {
      setUploading(false);
      if (fileRef.current) fileRef.current.value = '';
    }
  };

  return (
    <div className={`w-72 rounded-xl border-2 bg-gray-800 text-gray-200 shadow-2xl ${selected ? 'border-teal-400 ring-2 ring-teal-500' : 'border-teal-500'}`}>
      <Handle type="source" position={Position.Right} id="images" className="h-3 w-3 border-2 border-gray-400 bg-white" />
      <div className="rounded-t-lg bg-gray-700 p-2 text-center font-bold text-teal-400">Multi Image Input</div>
      <div className="space-y-3 p-4">
        <p className="text-xs text-gray-300">Upload images for a YOLO training dataset.</p>
        <div className="flex gap-2">
          {canEdit && <button disabled={uploading} onClick={() => fileRef.current?.click()} className="nodrag flex-1 rounded bg-teal-600 px-3 py-2 text-sm font-semibold text-white hover:bg-teal-500 disabled:cursor-wait disabled:bg-yellow-700">
            {uploading ? 'Uploading…' : 'Choose multiple images'}
          </button>}
          {lessonCtx && (
            <div className="relative nodrag">
              <button
                type="button"
                onClick={() => void openPicker()}
                className="h-full rounded border border-teal-600 px-3 py-2 text-xs font-semibold text-teal-300 hover:bg-teal-900/40"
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
                      onClick={() => void addLessonAsset(asset)}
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
        <input ref={fileRef} type="file" multiple accept=".jpg,.jpeg,.png,.bmp,.webp,.tif,.tiff" onChange={onUpload} className="hidden" />
        <p className="text-xs text-gray-400">{images.length ? `${images.length} image(s) ready for annotation` : 'No images uploaded yet'}</p>
        {!!images.length && <div className="max-h-24 overflow-y-auto rounded bg-gray-900 p-2 text-[10px] text-gray-300">
          {images.map((image, index) => (
            <div key={`${image.path}-${index}`} className="flex items-center gap-1">
              <span className="min-w-0 flex-1 truncate">{index + 1}. {image.name}</span>
              {canEdit && (
                <button type="button" disabled={uploading} onClick={() => removeImage(index)} aria-label={`เอารูป ${image.name} ออก`} title="เอารูปออก" className="nodrag shrink-0 rounded px-1.5 text-gray-400 hover:bg-gray-700 hover:text-red-400 disabled:opacity-40">
                  ✕
                </button>
              )}
            </div>
          ))}
        </div>}
        {error && <p className="text-xs text-red-400">{error}</p>}
      </div>

      <div className="grid grid-cols-4 border-t-2 border-gray-700 px-1 pb-2 pt-1.5 text-xs font-medium">
        <div className="flex flex-col-reverse items-center gap-1 py-1"><span className="text-red-400">start</span><div className={statusDot(data?.status === 'start', 'bg-red-500')} /></div>
        <div className="flex flex-col-reverse items-center gap-1 py-1"><span className="text-cyan-400">running</span><div className={statusDot(isRunning, 'bg-cyan-400 animate-pulse')} /></div>
        <div className="flex flex-col-reverse items-center gap-1 py-1"><span className="text-green-400">success</span><div className={statusDot(isSuccess, 'bg-green-500')} /></div>
        <div className="flex flex-col-reverse items-center gap-1 py-1"><span className="text-yellow-400">fault</span><div className={statusDot(isFault, 'bg-yellow-500')} /></div>
      </div>
    </div>
  );
});

export default MultiImageInputNode;
