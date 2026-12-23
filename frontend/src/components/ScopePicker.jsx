import "../styles/ScopePicker.css";

export default function ScopePicker({ docs, selected, onSelected, chapter, onChapter }) {
  const ready = docs.filter(doc => doc.status === "ready");
  if (!ready.length) return null;
  const toggle = id => onSelected(selected.includes(id)
    ? selected.filter(item => item !== id) : [...selected, id]);
  return <div className="scope-picker" aria-label="Search scope">
    <span>Search in</span>
    <label><input type="checkbox" checked={selected.length === 0}
      onChange={() => onSelected([])} />All files</label>
    {ready.map(doc => <label key={doc._id} title={doc.filename}>
      <input type="checkbox" checked={selected.includes(doc._id)} onChange={() => toggle(doc._id)} />
      {doc.filename}
    </label>)}
    <label>Chapter <input className="scope-chapter" type="number" min="1" max="999"
      value={chapter} onChange={event => onChapter(event.target.value)} placeholder="Any" /></label>
  </div>;
}
