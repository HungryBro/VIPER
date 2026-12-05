// ไฟล์ input ของบท: อัปโหลดแบบไม่สร้างไฟล์ซ้ำ (จุดตรวจ 3 ข้อ 5)
// แยกจาก learningApi.ts เพื่อให้เรียก listLessonAssets/uploadLessonAsset ตัวเดียวกับโหนด (ui_checks mock ไฟล์นั้นทั้งไฟล์)
import { listLessonAssets, uploadLessonAsset } from './learningApi';
import { apiFetch } from './http';
import { abs } from './api';
import type { LessonAsset } from '../platform/types';
import type { WorkflowTab } from '../types';

// มีไฟล์ของบทชื่อและขนาดเท่ากันอยู่แล้วให้ใช้ตัวเดิม ; ไฟล์ที่ซ่อนจากผู้เรียนใช้ไม่ได้ เพราะโหนด input ต้องแสดงให้ผู้เรียนเห็น
// shortcut: เทียบแค่ชื่อกับขนาด ไม่เทียบเนื้อไฟล์ ; ถ้าต้องแยกไฟล์ต่างเนื้อที่ขนาดเท่ากัน ให้ server เก็บ hash
export async function findOrUploadLessonAsset(lessonId: string, file: File): Promise<LessonAsset> {
  const existing = (await listLessonAssets(lessonId)).find((asset) => (
    asset.fileUrl && !asset.hiddenFromLearners && asset.source === 'upload'
    && asset.name === file.name && asset.size === file.size
  ));
  return existing ?? uploadLessonAsset(lessonId, file);
}

const SAMPLE_PREFIX = '/static/samples/';
const isSample = (value: unknown): value is string => typeof value === 'string' && value.startsWith(SAMPLE_PREFIX);

// Template ที่โหลดลงเฉลย (จุดตรวจ 3 ข้อ 4): ภาพ /static/samples ของโหนด input กลายเป็นไฟล์ของบท และย้ายกรอบของ
// yolo-dataset ไปใช้ path ใหม่ ; path อื่นที่ไม่ใช่ไฟล์ของบทนี้คงไว้และคืนใน skipped ให้แจ้งผู้สอน
// อัปโหลดครบก่อนจึงคืนโหนด ถ้าล้มกลางทางจะ throw และผู้เรียกไม่แตะ canvas
export async function adoptSampleImages(
  lessonId: string,
  nodes: WorkflowTab['nodes'],
): Promise<{ nodes: WorkflowTab['nodes']; skipped: string[] }> {
  const own = new Set((await listLessonAssets(lessonId)).map((asset) => asset.fileUrl));
  const moved = new Map<string, string>();
  const skipped = new Set<string>();
  const check = (value: unknown) => {
    if (typeof value === 'string' && value && !own.has(value)) skipped.add(value);
  };
  const adopt = async (path: string): Promise<string> => {
    const done = moved.get(path);
    if (done) return done;
    const response = await apiFetch(path);
    if (!response.ok) throw new Error(`โหลดภาพตัวอย่าง ${path} ไม่สำเร็จ`);
    const blob = await response.blob();
    const file = new File([blob], path.split('/').pop() || 'sample.png', { type: blob.type });
    const url = (await findOrUploadLessonAsset(lessonId, file)).fileUrl;
    if (!url) throw new Error(`อัปโหลดภาพ ${file.name} เป็นไฟล์ของบทไม่สำเร็จ`);
    moved.set(path, url);
    return url;
  };

  const withImages: WorkflowTab['nodes'] = [];
  for (const node of nodes) {
    const payload: Record<string, any> = node.data.payload || {};
    let next: Record<string, any> | null = null;
    if (node.type === 'image-input') {
      const sample = [payload.url, payload.path].find(isSample);
      if (sample) {
        const url = await adopt(sample);
        const preview = abs(url) || url;
        next = { ...payload, url, path: url, result_image_url: preview, result: { image: url, preview } };
      } else check(payload.url || payload.path);
    } else if (node.type === 'multi-image-input' && Array.isArray(payload.dataset_images)) {
      const images = [];
      for (const image of payload.dataset_images) {
        const sample = [image.path, image.url].find(isSample);
        if (sample) {
          const url = await adopt(sample);
          images.push({ ...image, path: url, url });
        } else {
          check(image.url || image.path);
          images.push(image);
        }
      }
      next = { ...payload, dataset_images: images };
    }
    withImages.push(next ? { ...node, data: { ...node.data, payload: next } } : node);
  }

  // กรอบอ้างรูปด้วย path (key) จึงย้ายหลังจากรู้ path ใหม่ของทุกรูปแล้ว
  const ready = withImages.map((node) => {
    const boxes = node.data.payload?.annotations_by_image as Record<string, unknown> | undefined;
    if (node.type !== 'yolo-dataset' || !boxes) return node;
    const annotations = Object.fromEntries(Object.entries(boxes).map(([key, value]) => {
      const url = moved.get(key);
      if (!url) check(key);
      return [url ?? key, value];
    }));
    return { ...node, data: { ...node.data, payload: { ...node.data.payload, annotations_by_image: annotations } } };
  });
  return { nodes: ready, skipped: [...skipped] };
}
