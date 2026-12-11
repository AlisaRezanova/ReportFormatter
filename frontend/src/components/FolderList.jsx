import { folderDragType, folderOptions } from '../folders.js'

export default function FolderList({ folders, value, onChange, excludedId = null, picker = false, onDropItem }) {
  const options = [{ id: null, label: 'Без папки', depth: 0 }, ...folderOptions(folders, excludedId)]
  return <div className="folder-list" role={picker ? 'group' : 'navigation'} aria-label="Папки">
    {options.map((folder) => {
      const active = folder.id === value
      const content = <>
        <svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinejoin="round" aria-hidden="true">
          <path d={folder.id === null ? 'M3 12l4-8h10l4 8v8H3z M3 12h6l1 3h4l1-3h6' : 'M3 5h7l2 2h9v13H3z'} />
        </svg>
        <span>{folder.name ?? folder.label}</span>
      </>
      const props = { className: 'folder-item', style: { '--depth': Math.min(folder.depth, 6) } }
      if (picker) return <label key={folder.id ?? 'root'} {...props}>
        {content}
        <input type="radio" name="destination" autoFocus={active} checked={active} onChange={() => onChange(folder.id)} />
      </label>
      return <button key={folder.id ?? 'root'} type="button" {...props}
        aria-current={active ? 'location' : undefined} onClick={() => onChange(folder.id)}
        onDragOver={(event) => {
          if (!onDropItem || active || !event.dataTransfer.types.includes(folderDragType)) return
          event.preventDefault()
          event.dataTransfer.dropEffect = 'move'
          event.currentTarget.classList.add('drop-target')
        }}
        onDragLeave={(event) => event.currentTarget.classList.remove('drop-target')}
        onDrop={(event) => {
          event.preventDefault()
          event.currentTarget.classList.remove('drop-target')
          const item = event.dataTransfer.getData(folderDragType).match(/^(report|rule|draft):(\d+)$/)
          if (item && !active) onDropItem?.(item[1], Number(item[2]), folder.id)
        }}>{content}</button>
    })}
  </div>
}
