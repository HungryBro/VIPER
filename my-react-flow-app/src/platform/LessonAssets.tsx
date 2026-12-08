// ไฟล์ของบท (T2): LessonAssetsSection ให้ผู้สอนจัดการใน LessonEditor, LessonDocuments ให้ผู้อ่านในหน้าบทเรียน
// ชื่อไฟล์และ URL แสดงเป็นข้อความของ React เท่านั้น
import { useEffect, useRef, useState } from 'react';
import { Box, Download, ExternalLink, Eye, EyeOff, FileArchive, FileImage, FileText, Link2, Plus, Trash2, Upload } from 'lucide-react';

import { apiUrl } from '../lib/http';
import { addLessonLink, deleteLessonAsset, getLessonActivity, listLessonAssets, updateLessonAsset, uploadLessonAsset } from '../lib/learningApi';
import { useToast } from './toast';
import type { LessonAsset, LessonAssetKind } from './types';
import { errorText, useLoaded } from './useLoaded';
import { Badge, Button } from './ui';

const ACCEPT = '.jpg,.jpeg,.png,.webp,.pdf,.docx,.pptx,.zip';
const MB = 1024 * 1024;
const TOO_LARGE = 'ไฟล์ใหญ่เกินกำหนด (ภาพ/PDF/เอกสาร 20 MB, dataset zip 200 MB)';
const FAILED = 'บันทึกไม่สำเร็จ ลองใหม่อีกครั้ง';
const LOAD_FAILED = 'โหลดไฟล์ของบทไม่สำเร็จ';

const KINDS: Record<LessonAssetKind, { icon: typeof FileText; label: string }> = {
  image: { icon: FileImage, label: 'ภาพ' },
  dataset: { icon: FileArchive, label: 'Dataset' },
  model: { icon: Box, label: 'Model' },
  document: { icon: FileText, label: 'เอกสาร' },
  link: { icon: Link2, label: 'ลิงก์' },
};
const GROUPS = {
  lab: { title: 'ไฟล์สำหรับ Lab', kinds: ['image', 'dataset', 'model'] },
  reading: { title: 'เอกสารอ่าน', kinds: ['document', 'link'] },
} satisfies Record<string, { title: string; kinds: LessonAssetKind[] }>;

const inGroup = (assets: LessonAsset[], group: keyof typeof GROUPS) =>
  assets.filter((asset) => (GROUPS[group].kinds as LessonAssetKind[]).includes(asset.kind));

const sizeText = (bytes: number) =>
  bytes < MB ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / MB).toFixed(1)} MB`;

// เฉพาะเตือนก่อนส่งเพื่อไม่ให้รอเปล่า server ตัดสินจากเนื้อไฟล์อีกครั้ง
const sizeLimit = (file: File) => (file.name.toLowerCase().endsWith('.zip') ? 200 : 20) * MB;

const isWebLink = (value: string) => {
  try {
    return /^https?:\/\//i.test(value) && Boolean(new URL(value).hostname) && !/\s/.test(value);
  } catch {
    return false;
  }
};

function AssetRow({ asset, children }: { asset: LessonAsset; children?: React.ReactNode }) {
  const { icon: Icon, label } = KINDS[asset.kind];
  return (
    <li className="asset-row">
      <Icon size={17} aria-hidden="true" />
      <div className="asset-text">
        <span className="asset-name">{asset.name}</span>
        <small className="muted">
          {label}
          {asset.size !== null && ` · ${sizeText(asset.size)}`}
        </small>
        {asset.kind === 'link' && <small className="muted asset-url" title={asset.url ?? undefined}>{asset.url}</small>}
        {asset.source === 'answer_run' && <Badge>จากเฉลย{asset.answerVersion ? ` v${asset.answerVersion}` : ''}</Badge>}
        {asset.usedInAnswer && <Badge>ใช้ในเฉลย</Badge>}
        {asset.hiddenFromLearners && <Badge tone="amber">ซ่อนจากผู้เรียน</Badge>}
      </div>
      {children && <div className="asset-actions">{children}</div>}
    </li>
  );
}

function AssetList({ title, assets, actions }: { title: string; assets: LessonAsset[]; actions?: (asset: LessonAsset) => React.ReactNode }) {
  return (
    <div className="asset-group" role="group" aria-label={title}>
      <h4>{title}</h4>
      {assets.length ? (
        <ul>
          {assets.map((asset) => (
            <AssetRow key={asset.id} asset={asset}>
              {actions?.(asset)}
            </AssetRow>
          ))}
        </ul>
      ) : (
        <p className="muted small">ยังไม่มีไฟล์</p>
      )}
    </div>
  );
}

// อัปโหลด เพิ่มลิงก์ และลบมีผลทันที ไม่ผูกกับปุ่ม "บันทึกบทเรียน" ของฟอร์มที่ครอบอยู่
// section นี้อยู่ใน <form> ของ LessonEditor จึงไม่มี form ซ้อน และช่องลิงก์ไม่มี required/type=url
// (ไม่งั้นค่าค้างในช่องลิงก์จะขวางการบันทึกบทเรียน)
export function LessonAssetsSection({ lessonId, hasLab, onUploadingChange }: { lessonId: string; hasLab: boolean; onUploadingChange: (uploading: boolean) => void }) {
  const notify = useToast();
  // โหลดไม่ได้ = ไม่แสดงรุ่นเฉลย รายการไฟล์ยังใช้ได้ตามปกติ
  const activity = useLoaded(() => (hasLab ? getLessonActivity(lessonId).catch(() => null) : Promise.resolve(null)), LOAD_FAILED);
  const initial = useLoaded(() => listLessonAssets(lessonId), LOAD_FAILED);
  const [reloaded, setReloaded] = useState<LessonAsset[] | null>(null);
  const [progress, setProgress] = useState<{ n: number; m: number } | null>(null);
  const [busy, setBusy] = useState(false);
  const [name, setName] = useState('');
  const [url, setUrl] = useState('');
  const input = useRef<HTMLInputElement>(null);
  // ปิดหน้าต่าง (หรือออกจากหน้า) ระหว่างอัปโหลด: ไฟล์ที่ยังไม่ส่งถูกยกเลิก
  const closed = useRef(false);
  useEffect(() => {
    closed.current = false;
    return () => {
      closed.current = true;
    };
  }, []);
  const assets = reloaded ?? initial.data ?? [];

  const reload = async () => {
    try {
      setReloaded(await listLessonAssets(lessonId));
    } catch (failure) {
      notify(errorText(failure, LOAD_FAILED));
    }
  };

  const upload = async (files: File[]) => {
    // toast แสดงได้ทีละข้อความ จึงสะสมไฟล์ที่ล้มเหลวไว้ในข้อความเดียว ข้อความหลังไม่ทับของก่อนหน้า
    const failures: string[] = [];
    onUploadingChange(true);
    for (const [index, file] of files.entries()) {
      if (closed.current) return;
      setProgress({ n: index + 1, m: files.length });
      try {
        if (file.size > sizeLimit(file)) throw new Error(TOO_LARGE);
        await uploadLessonAsset(lessonId, file);
        if (!closed.current) await reload();
      } catch (failure) {
        failures.push(`${file.name}: ${errorText(failure, FAILED)}`);
        notify(failures.join(' · '));
      }
    }
    if (!failures.length) notify(`อัปโหลดแล้ว ${files.length} ไฟล์`);
    if (closed.current) return;
    setProgress(null);
    onUploadingChange(false);
  };

  const change = async (action: () => Promise<unknown>, done: string) => {
    setBusy(true);
    try {
      await action();
      notify(done);
      await reload();
      return true;
    } catch (failure) {
      notify(errorText(failure, FAILED));
      return false;
    } finally {
      setBusy(false);
    }
  };

  const addLink = async () => {
    const link = { name: name.trim(), url: url.trim() };
    if (busy) return;
    if (!link.name) return notify('ใส่ชื่อลิงก์ก่อน');
    if (!isWebLink(link.url)) return notify('ลิงก์ต้องขึ้นต้นด้วย http:// หรือ https://');
    if (await change(() => addLessonLink(lessonId, link), 'เพิ่มลิงก์แล้ว')) {
      setName('');
      setUrl('');
    }
  };
  const linkKey = (event: React.KeyboardEvent) => {
    if (event.key !== 'Enter') return;
    event.preventDefault(); // Enter ในช่องลิงก์ต้องไม่บันทึกบทเรียน
    void addLink();
  };

  const remove = (asset: LessonAsset) => {
    if (window.confirm(`ลบไฟล์ ${asset.name}? ผู้เรียนจะเปิดไฟล์นี้ไม่ได้อีก`)) {
      void change(() => deleteLessonAsset(asset.id), 'ลบไฟล์แล้ว');
    }
  };

  const toggleHidden = (asset: LessonAsset) =>
    void change(
      () => updateLessonAsset(asset.id, !asset.hiddenFromLearners),
      asset.hiddenFromLearners ? 'แสดงให้ผู้เรียนแล้ว' : 'ซ่อนจากผู้เรียนแล้ว',
    );

  const actions = (asset: LessonAsset) => (
    <>
      <ReaderLink asset={asset} />
      <button
        type="button"
        className="icon-btn"
        aria-label={asset.hiddenFromLearners ? `แสดง ${asset.name} ให้ผู้เรียน` : `ซ่อน ${asset.name} จากผู้เรียน`}
        aria-pressed={asset.hiddenFromLearners}
        title={asset.hiddenFromLearners ? 'แสดงให้ผู้เรียน' : 'ซ่อนจากผู้เรียน'}
        disabled={busy}
        onClick={() => toggleHidden(asset)}
      >
        {asset.hiddenFromLearners ? <EyeOff size={15} /> : <Eye size={15} />}
      </button>
      <button type="button" className="icon-btn" aria-label={`ลบ ${asset.name}`} disabled={busy} onClick={() => remove(asset)}>
        <Trash2 size={15} />
      </button>
    </>
  );

  return (
    <section className="lesson-assets" aria-label="ไฟล์ของบท">
      <div className="lesson-assets-heading">
        <div>
          <h3>ไฟล์ของบท</h3>
          <p className="muted small">ไฟล์บันทึกทันทีที่อัปโหลด</p>
          {activity.data?.hasAnswer && <p className="muted small">เฉลยตอนนี้ v{activity.data.version}</p>}
        </div>
        <input
          ref={input}
          type="file"
          multiple
          hidden
          accept={ACCEPT}
          aria-label="เลือกไฟล์ของบท"
          onChange={(event) => {
            const files = [...(event.target.files ?? [])];
            event.target.value = '';
            if (files.length) void upload(files);
          }}
        />
        <Button kind="secondary" disabled={Boolean(progress) || initial.loading} onClick={() => input.current?.click()}>
          <Upload size={15} />
          อัปโหลดไฟล์
        </Button>
      </div>
      <p className="muted small" role="status">
        {progress ? `กำลังอัปโหลด ${progress.n}/${progress.m}` : initial.loading ? 'กำลังโหลด...' : ''}
      </p>
      {initial.error && !reloaded && <div className="validation-message" role="alert">{initial.error}</div>}
      <AssetList title={GROUPS.lab.title} assets={inGroup(assets, 'lab')} actions={actions} />
      <AssetList title={GROUPS.reading.title} assets={inGroup(assets, 'reading')} actions={actions} />
      <div className="asset-link-form">
        <label className="field">
          ชื่อลิงก์
          <input maxLength={200} value={name} onChange={(event) => setName(event.target.value)} onKeyDown={linkKey} />
        </label>
        <label className="field">
          URL
          <input inputMode="url" maxLength={1000} placeholder="https://" value={url} onChange={(event) => setUrl(event.target.value)} onKeyDown={linkKey} />
        </label>
        <Button kind="secondary" disabled={busy || !name.trim() || !url.trim()} onClick={() => void addLink()}>
          <Plus size={15} />
          เพิ่มลิงก์
        </Button>
      </div>
    </section>
  );
}

// ภาพและ PDF เปิดในแท็บใหม่ ลิงก์ภายนอกก็เช่นกัน ; ไฟล์อื่น server ส่งเป็น attachment จึงดาวน์โหลดโดยไม่ออกจากหน้า
function ReaderLink({ asset }: { asset: LessonAsset }) {
  if (asset.kind === 'link') {
    return (
      <a className="text-btn" href={asset.url ?? undefined} target="_blank" rel="noopener noreferrer" aria-label={`เปิดลิงก์ ${asset.name}`}>
        <ExternalLink size={13} />
        เปิดลิงก์
      </a>
    );
  }
  if (!asset.fileUrl) return null;
  const inline = asset.contentType === 'application/pdf' || Boolean(asset.contentType?.startsWith('image/'));
  return inline ? (
    <a className="text-btn" href={apiUrl(asset.fileUrl)} target="_blank" rel="noopener noreferrer" aria-label={`เปิด ${asset.name}`}>
      <Eye size={13} />
      เปิด
    </a>
  ) : (
    <a className="text-btn" href={apiUrl(asset.fileUrl)} rel="noopener noreferrer" aria-label={`ดาวน์โหลด ${asset.name}`}>
      <Download size={13} />
      ดาวน์โหลด
    </a>
  );
}

// ใช้เฉพาะกับผู้ที่เปิดเนื้อหาบทได้ (หน้าล็อกต้องไม่ mount จึงไม่มีคำขอ /assets) ไม่มีไฟล์ = ไม่แสดง
export function LessonDocuments({ lessonId }: { lessonId: string }) {
  const loaded = useLoaded(() => listLessonAssets(lessonId), LOAD_FAILED);
  const assets = loaded.data ?? [];
  if (loaded.error) return <div className="validation-message" role="alert">{loaded.error}</div>;
  if (!assets.length) return null;
  const reading = inGroup(assets, 'reading');
  const lab = inGroup(assets, 'lab');
  return (
    <section className="panel lesson-reading lesson-documents">
      <h2>เอกสารประกอบ</h2>
      {reading.length > 0 && (
        <AssetList title={GROUPS.reading.title} assets={reading} actions={(asset) => <ReaderLink asset={asset} />} />
      )}
      {lab.length > 0 && (
        <>
          <AssetList title={GROUPS.lab.title} assets={lab} />
          <p className="muted small">ใช้ไฟล์เหล่านี้ได้ใน Lab ของบทนี้</p>
        </>
      )}
    </section>
  );
}
