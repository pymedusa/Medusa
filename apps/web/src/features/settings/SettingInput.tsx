import { ServerPathInput } from "../../components/ServerPathInput";
import { ThemeSelect } from "./ThemeSelect";
import { RootDirectoryControl } from "./RootDirectoryControl";
import { DefaultQualityControl } from "./DefaultQualityControl";
import { choices, displayName, type FieldSpec } from "./configuration";
type Props = {
  id: string;
  spec: FieldSpec;
  value: string | boolean;
  onChange: (value: string | boolean) => void;
  onBlur: () => void;
};
export function SettingInput({ id, spec, value, onChange, onBlur }: Props) {
  if (spec.path === "rootDirs")
    return <RootDirectoryControl id={id} value={String(value)} onChange={onChange} />;
  if (spec.path === "showDefaults.quality")
    return <DefaultQualityControl id={id} value={String(value)} onChange={onChange} />;
  if (
    [
      "clients.nzb.dir",
      "clients.rss.dir",
      "clients.torrents.dir",
      "clients.torrents.path",
      "clients.torrents.seedLocation",
      "postProcessing.defaultClientPath",
      "postProcessing.showDownloadDir",
      "postProcessing.ffmpeg.path",
      "logs.actualLogDir",
      "webInterface.httpsCert",
      "webInterface.httpsKey",
    ].includes(spec.path)
  )
    return (
      <ServerPathInput
        id={id}
        label={spec.label}
        title={spec.label}
        value={String(value)}
        onChange={onChange}
        onBlur={onBlur}
        includeFiles={/https(Cert|Key)$/.test(spec.path)}
      />
    );
  if (spec.path === "layout.themeName")
    return <ThemeSelect id={id} value={String(value)} onChange={onChange} />;
  if (spec.type === "boolean")
    return (
      <input
        className="medusa-toggle"
        id={id}
        type="checkbox"
        aria-label={spec.label}
        checked={Boolean(value)}
        onChange={(event) => onChange(event.target.checked)}
        onBlur={onBlur}
        aria-describedby={`${id}-hint`}
      />
    );
  const options =
    choices[spec.path] ??
    spec.options?.map((option) => ({ value: option, label: displayName(option) }));
  if (options)
    return (
      <select
        id={id}
        aria-label={spec.label}
        value={String(value)}
        onChange={(event) => onChange(event.target.value)}
        onBlur={onBlur}
      >
        {!options.some((option) => option.value === String(value)) && (
          <option value={String(value)}>{String(value) || "Not set"}</option>
        )}
        {options.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
    );
  if (spec.type === "list")
    return (
      <textarea
        id={id}
        rows={3}
        aria-label={spec.label}
        value={String(value)}
        onChange={(event) => onChange(event.target.value)}
        onBlur={onBlur}
        aria-describedby={`${id}-hint`}
      />
    );
  const secret = /password|api.?key|token|secret|passkey|\.pass$|\.pin$/i.test(spec.path);
  const type = secret ? "password" : ["integer", "number"].includes(spec.type) ? "number" : "text";
  return (
    <input
      id={id}
      type={type}
      aria-label={spec.label}
      step={spec.type === "integer" ? 1 : "any"}
      value={String(value)}
      onChange={(event) => onChange(event.target.value)}
      onBlur={onBlur}
      autoComplete={secret ? "new-password" : "off"}
      aria-describedby={`${id}-hint`}
    />
  );
}
