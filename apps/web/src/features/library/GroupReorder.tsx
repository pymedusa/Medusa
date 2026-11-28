export function GroupReorder({
  title,
  groups,
  onReorder,
}: {
  title: string;
  groups: string[];
  onReorder: (groups: string[]) => void;
}) {
  const index = groups.indexOf(title);
  if (index < 0) return null;
  function move(from: number, to: number) {
    const updated = [...groups];
    const [entry] = updated.splice(from, 1);
    if (!entry || to < 0 || to >= groups.length) return;
    updated.splice(to, 0, entry);
    onReorder(updated);
  }
  return (
    <div className="group-reorder">
      <button
        type="button"
        className="plain-button group-drag-handle"
        draggable
        aria-label={`Drag ${title} to reorder`}
        onDragStart={(event) => event.dataTransfer.setData("text/plain", title)}
        onDragOver={(event) => event.preventDefault()}
        onDrop={(event) => {
          event.preventDefault();
          const from = groups.indexOf(event.dataTransfer.getData("text/plain"));
          if (from >= 0) move(from, index);
        }}
      >
        ☰
      </button>
      <button
        type="button"
        className="plain-button group-move"
        disabled={index === 0}
        aria-label={`Move ${title} up`}
        onClick={() => move(index, index - 1)}
      >
        ↑
      </button>
      <button
        type="button"
        className="plain-button group-move"
        disabled={index === groups.length - 1}
        aria-label={`Move ${title} down`}
        onClick={() => move(index, index + 1)}
      >
        ↓
      </button>
    </div>
  );
}
