import { useEffect, useRef } from 'react';
import { EditorContent, useEditor, useEditorState, type Editor } from '@tiptap/react';
import StarterKit from '@tiptap/starter-kit';
import Underline from '@tiptap/extension-underline';
import Subscript from '@tiptap/extension-subscript';
import Superscript from '@tiptap/extension-superscript';
import Link from '@tiptap/extension-link';

type Tool = { label: string; text: string; run: (e: Editor) => void; active?: (e: Editor) => boolean; off?: (e: Editor) => boolean };

const setLink = (editor: Editor) => {
  const previous = editor.getAttributes('link').href as string | undefined;
  const url = window.prompt('ที่อยู่ลิงก์ (http, https หรือ mailto) เว้นว่างเพื่อลบลิงก์', previous ?? 'https://');
  if (url === null) return;
  if (!url.trim()) editor.chain().focus().extendMarkRange('link').unsetLink().run();
  else editor.chain().focus().extendMarkRange('link').setLink({ href: url.trim() }).run();
};

const TOOLS: (Tool | 'sep')[] = [
  { label: 'ตัวหนา', text: 'B', run: (e) => e.chain().focus().toggleBold().run(), active: (e) => e.isActive('bold') },
  { label: 'ตัวเอียง', text: 'I', run: (e) => e.chain().focus().toggleItalic().run(), active: (e) => e.isActive('italic') },
  { label: 'ขีดเส้นใต้', text: 'U', run: (e) => e.chain().focus().toggleUnderline().run(), active: (e) => e.isActive('underline') },
  { label: 'ขีดฆ่า', text: 'S', run: (e) => e.chain().focus().toggleStrike().run(), active: (e) => e.isActive('strike') },
  { label: 'ตัวห้อย', text: 'x₂', run: (e) => e.chain().focus().toggleSubscript().run(), active: (e) => e.isActive('subscript') },
  { label: 'ตัวยก', text: 'x²', run: (e) => e.chain().focus().toggleSuperscript().run(), active: (e) => e.isActive('superscript') },
  'sep',
  { label: 'หัวข้อใหญ่ (H2)', text: 'H2', run: (e) => e.chain().focus().toggleHeading({ level: 2 }).run(), active: (e) => e.isActive('heading', { level: 2 }) },
  { label: 'หัวข้อย่อย (H3)', text: 'H3', run: (e) => e.chain().focus().toggleHeading({ level: 3 }).run(), active: (e) => e.isActive('heading', { level: 3 }) },
  { label: 'รายการจุด', text: '•≡', run: (e) => e.chain().focus().toggleBulletList().run(), active: (e) => e.isActive('bulletList') },
  { label: 'รายการเลข', text: '1.', run: (e) => e.chain().focus().toggleOrderedList().run(), active: (e) => e.isActive('orderedList') },
  { label: 'ลิงก์', text: '🔗', run: setLink, active: (e) => e.isActive('link') },
  'sep',
  { label: 'ล้างรูปแบบ', text: 'Tx', run: (e) => e.chain().focus().unsetAllMarks().clearNodes().run() },
  { label: 'ย้อนกลับ', text: '↶', run: (e) => e.chain().focus().undo().run(), off: (e) => !e.can().undo() },
  { label: 'ทำซ้ำ', text: '↷', run: (e) => e.chain().focus().redo().run(), off: (e) => !e.can().redo() },
];

function Toolbar({ editor }: { editor: Editor }) {
  // ให้ปุ่มอัปเดตสถานะ active ทุกครั้งที่เลือกข้อความหรือแก้เนื้อหา
  useEditorState({ editor, selector: (s) => s.transactionNumber });
  return (
    <div className="rich-toolbar" role="toolbar" aria-label="แถบเครื่องมือจัดรูปแบบ">
      {TOOLS.map((tool, index) => {
        if (tool === 'sep') return <span key={index} className="rich-toolbar-sep" aria-hidden="true" />;
        const active = tool.active?.(editor) ?? false;
        return (
          <button
            key={tool.label}
            type="button"
            className={`rich-tool${active ? ' active' : ''}`}
            aria-label={tool.label}
            title={tool.label}
            aria-pressed={tool.active ? active : undefined}
            disabled={tool.off?.(editor)}
            onMouseDown={(event) => event.preventDefault()}
            onClick={() => tool.run(editor)}
          >
            {tool.text}
          </button>
        );
      })}
    </div>
  );
}

export default function RichTextEditorImpl({ value, onChange, label }: { value: string; onChange: (html: string) => void; label: string }) {
  const last = useRef(value); // ค่าล่าสุดที่ editor รู้ (getHTML ใช้ไม่ได้ก่อน view พร้อม)
  const editor = useEditor({
    extensions: [
      StarterKit.configure({
        heading: { levels: [2, 3] },
        underline: false,
        link: false,
        blockquote: false,
        code: false,
        codeBlock: false,
        horizontalRule: false,
      }),
      Underline,
      Subscript,
      Superscript,
      Link.configure({ openOnClick: false, autolink: false, protocols: ['mailto'], HTMLAttributes: { rel: 'noopener noreferrer' } }),
    ],
    content: value,
    editorProps: { attributes: { 'aria-label': label, role: 'textbox', 'aria-multiline': 'true', class: 'rich-editor-body markdown-body' } },
    onUpdate: ({ editor: e }) => {
      last.current = e.isEmpty ? '' : e.getHTML();
      onChange(last.current);
    },
  });
  useEffect(() => {
    if (editor && value !== last.current) {
      last.current = value;
      editor.commands.setContent(value, { emitUpdate: false });
    }
  }, [editor, value]);
  if (!editor) return null;
  return (
    <div className="rich-editor">
      <Toolbar editor={editor} />
      <EditorContent editor={editor} />
    </div>
  );
}
