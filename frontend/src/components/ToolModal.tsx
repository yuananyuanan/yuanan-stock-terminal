import { useEffect, type ReactNode } from 'react'

interface ToolModalProps {
  title?: string
  badge?: string
  onClose: () => void
  children: ReactNode
}

// 统一工具栏工具的弹窗容器：全屏毛玻璃遮罩 + 标题栏 + 关闭按钮
// 支持 Esc 关闭、点击遮罩空白处关闭；入场淡入 + 弹出动画
export default function ToolModal({ title, badge, onClose, children }: ToolModalProps) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  return (
    <div className="tool-modal-overlay" onClick={onClose}>
      <button className="tool-modal-close" onClick={onClose} aria-label="关闭">×</button>
      <div className="tool-modal-card" onClick={e => e.stopPropagation()}>
        {title && (
          <div className="tool-modal-head">
            <span className="tool-modal-title">{title}</span>
            {badge && <span className="beta-badge">{badge}</span>}
          </div>
        )}
        <div className="tool-modal-body">{children}</div>
      </div>
    </div>
  )
}
