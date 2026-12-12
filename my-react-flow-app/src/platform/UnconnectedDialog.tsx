// Q183: ก่อนส่งงาน เตือนโหนดที่ต่อ input ไม่ครบ ซึ่ง server จะข้ามตอนตรวจ (Q184)
// /lab อยู่นอก Layout ของแพลตฟอร์ม จึงห่อด้วย .viper-platform เองเหมือน AnswerConfirmDialog
import { usePlatformTheme } from './theme';
import { Button, Modal } from './ui';

export type UnconnectedNode = { id: string; name: string; locked: boolean };

export default function UnconnectedDialog({
  nodes,
  onRemove,
  onKeep,
  onCancel,
}: {
  nodes: UnconnectedNode[];
  onRemove: () => void;
  onKeep: () => void;
  onCancel: () => void;
}) {
  const [theme] = usePlatformTheme();
  const removable = nodes.some((node) => !node.locked);
  return (
    <div className="viper-platform" data-theme={theme}>
      <Modal title="มีโหนดที่ต่อ input ไม่ครบ" onClose={onCancel}>
        <div className="modal-body">
          <p>โหนดเหล่านี้จะไม่ถูกตรวจ และไม่นับเป็นผลของเกณฑ์ใด</p>
          <ul className="unconnected-list">
            {nodes.map((node) => (
              <li key={node.id}>
                {node.name}
                {node.locked && <span className="muted small"> (ผู้สอนล็อกไว้ ลบไม่ได้)</span>}
              </li>
            ))}
          </ul>
        </div>
        <div className="modal-actions">
          <Button kind="secondary" type="button" onClick={onCancel}>ยกเลิก</Button>
          <Button kind="secondary" type="button" onClick={onKeep}>ส่งโดยปล่อยไว้</Button>
          {removable && <Button type="button" onClick={onRemove} autoFocus>ลบโหนดเหล่านี้แล้วส่ง</Button>}
        </div>
      </Modal>
    </div>
  );
}
