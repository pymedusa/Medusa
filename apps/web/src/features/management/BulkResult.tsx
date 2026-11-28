import { record, text } from "../activity/data";
export function BulkResult({ result }: { result: unknown }) {
  const data = record(result);
  const errors = Number(data.errors ?? 0);
  const showErrors = Object.entries(record(data.shows));
  return (
    <div className="panel">
      <output className={errors || showErrors.length ? "error" : "success"}>
        {errors
          ? `The operation finished with ${errors} errors. Check the application logs.`
          : showErrors.length
            ? "Some show operations could not be completed."
            : "The selected operation has been submitted."}
      </output>
      {showErrors.length > 0 && (
        <ul>
          {showErrors.map(([show, messages]) => (
            <li key={show}>
              {show}: {text(messages)}
            </li>
          ))}
        </ul>
      )}
      {data.totals !== undefined && (
        <dl className="grid gap-2 sm:grid-cols-3">
          {Object.entries(record(data.totals)).map(([key, value]) => (
            <div key={key}>
              <dt>{key}</dt>
              <dd>{text(value)}</dd>
            </div>
          ))}
        </dl>
      )}
    </div>
  );
}
