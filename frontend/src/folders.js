export function folderTrail(folders, id) {
  const result = [], seen = new Set()
  let current = folders.find((item) => item.id === id)
  while (current && !seen.has(current.id)) {
    seen.add(current.id)
    result.unshift(current)
    current = folders.find((item) => item.id === current.parent_id)
  }
  return result
}

export function folderOptions(folders, excludedId = null) {
  const result = []
  const visit = (parent, depth, seen) => {
    for (const folder of folders.filter((item) => item.parent_id === parent).sort((a, b) => a.name.localeCompare(b.name, 'ru'))) {
      if (folder.id === excludedId || seen.has(folder.id)) continue
      result.push({ ...folder, depth, label: `${'　'.repeat(depth)}${folder.name}` })
      visit(folder.id, depth + 1, new Set([...seen, folder.id]))
    }
  }
  visit(null, 0, new Set())
  return result
}

export function folderFromParams(params) {
  const raw = params.get('folder')
  return raw && /^\d+$/.test(raw) && Number.isSafeInteger(Number(raw)) ? Number(raw) : null
}

export const folderDragType = 'application/x-reportformatter-item'

export function draggableItem(kind, id, enabled) {
  if (!enabled) return {}
  return {
    draggable: true,
    onDragStart(event) {
      event.dataTransfer.effectAllowed = 'move'
      event.dataTransfer.setData(folderDragType, `${kind}:${id}`)
    },
  }
}
