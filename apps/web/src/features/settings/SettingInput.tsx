import { numericSettingLimits } from "./setting-limits";
import { SettingSelect } from "./SettingSelect";
import { ServerPathInput } from "../../components/ServerPathInput";
import { ThemeSelect } from "./ThemeSelect";
import { RootDirectoryControl } from "./RootDirectoryControl";
import { DefaultQualityControl } from "./DefaultQualityControl";
import { type FieldSpec } from "./configuration";
import { CustomLogsControl } from "./CustomLogsControl";
import { SettingChoiceInput } from "./SettingChoiceInput";
import {
  hasDynamicSettingOptions,
  staticSettingOptions,
  type SettingOptionContext,
} from "./setting-options";
type Props = {
  id: string;
  spec: FieldSpec;
  value: string | boolean;
  onChange: (value: string | boolean) => void;
  onBlur: () => void;
  optionContext?: SettingOptionContext;
};
export function SettingInput({ id, spec, value, onChange, onBlur, optionContext }: Props) {
  if (spec.path === "logs.custom")
    return <CustomLogsControl id={id} value={String(value)} onChange={onChange} />;
  if (hasDynamicSettingOptions(spec.path))
    return (
      <SettingChoiceInput
        id={id}
        spec={spec}
        value={value}
        onChange={onChange}
        onBlur={onBlur}
        optionContext={optionContext}
      />
    );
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
      "sslCaBundle",
      "git.path",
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
        includeFiles={[
          "webInterface.httpsCert",
          "webInterface.httpsKey",
          "sslCaBundle",
          "git.path",
        ].includes(spec.path)}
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
        disabled={spec.disabled}
        aria-label={spec.label}
        checked={Boolean(value)}
        onChange={(event) => onChange(event.target.checked)}
        onBlur={onBlur}
        aria-describedby={`${id}-hint`}
      />
    );
  const options = staticSettingOptions(spec);
  if (options)
    return (
      <SettingSelect
        id={id}
        label={spec.label}
        value={value}
        onChange={onChange}
        onBlur={onBlur}
        options={options}
      />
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
  const limits = numericSettingLimits(spec);
  const secret = /password|api.?key|token|secret|passkey|\.pass$|\.pin$/i.test(spec.path);
  const type = secret ? "password" : ["integer", "number"].includes(spec.type) ? "number" : "text";
  return (
    <input
      id={id}
      type={type}
      aria-label={spec.label}
      min={limits.min}
      max={limits.max}
      step={limits.step ?? (spec.type === "integer" ? 1 : "any")}
      value={String(value)}
      onChange={(event) => onChange(event.target.value)}
      onBlur={onBlur}
      autoComplete={secret ? "new-password" : "off"}
      aria-describedby={`${id}-hint`}
    />
  );
}
