import { renderToStaticMarkup } from 'react-dom/server';
import { Markdown } from './ui';

// บทเก่าที่มีแต่ Markdown: ใช้เป็นค่าเริ่มต้นของ editor (ไม่แก้ *_md)
export const initialHtml = (html: string, md: string): string =>
  html.trim() || !md.trim() ? html : renderToStaticMarkup(<Markdown text={md} />);
