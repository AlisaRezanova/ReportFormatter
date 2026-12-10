import { folderOptions } from '../folders.js'

export default function FolderSelect({ folders, value, onChange, label = 'Папка', excludedId = null, disabled = false }) {
  return <label className="field"><span>{label}</span>
    <select aria-label={label} disabled={disabled} value={value ?? ''} onChange={(event) => onChange(event.target.value ? Number(event.target.value) : null)}>
      <option value="">Без папки</option>
      {folderOptions(folders, excludedId).map((folder) => <option value={folder.id} key={folder.id}>{folder.label}</option>)}
    </select>
  </label>
}
