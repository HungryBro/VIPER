import { lazy, Suspense } from 'react';
import DOMPurify from 'dompurify';
import { Markdown } from './ui';

// ต้องตรงกับ server/html_sanitize.py
const PURIFY_CONFIG = {
  ALLOWED_TAGS: ['p', 'br', 'strong', 'em', 'u', 's', 'sub', 'sup', 'h2', 'h3', 'ul', 'ol', 'li', 'a'],
  ALLOWED_ATTR: ['href'],
  ALLOWED_URI_REGEXP: /^(?:https?|mailto):/i,
};
DOMPurify.addHook('afterSanitizeAttributes', (node) => {
  if (node.tagName === 'A') node.setAttribute('rel', 'noopener noreferrer');
});

// html ว่าง → แสดง Markdown เดิม (บทเก่า)
export function RichContent({ html = '', md = '', empty }: { html?: string; md?: string; empty?: React.ReactNode }) {
  if (html.trim()) {
    return <div className="markdown-body rich-content" dangerouslySetInnerHTML={{ __html: DOMPurify.sanitize(html, PURIFY_CONFIG) }} />;
  }
  return md.trim() ? <Markdown text={md} /> : <>{empty ?? null}</>;
}

// tiptap หนักราว 200 kB (gzip) จึงโหลดเมื่อเปิด editor เท่านั้น
const EditorImpl = lazy(() => import('./RichTextEditor'));

export function RichTextEditor(props: { value: string; onChange: (html: string) => void; label: string }) {
  return (
    <Suspense fallback={<div className="rich-editor" role="status" aria-busy="true"><p className="muted small" style={{ padding: 12 }}>กำลังโหลดตัวแก้ไข...</p></div>}>
      <EditorImpl {...props} />
    </Suspense>
  );
}
