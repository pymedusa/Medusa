import { SettingSelect } from "./SettingSelect";
import { useState } from "react";
import { useConfiguration } from "./useConfiguration";
import { settingOptions, type SettingOptionContext } from "./setting-options";
import type { FieldSpec } from "./configuration";

export function SettingChoiceInput({
  id,
  spec,
  value,
  onChange,
  onBlur,
  optionContext,
}: {
  id: string;
  spec: FieldSpec;
  value: string | boolean;
  onChange: (value: string | boolean) => void;
  onBlur: () => void;
  optionContext?: SettingOptionContext;
}) {
  const configuration = useConfiguration();
  const [sample] = useState(() => new Date());
  const options = settingOptions(spec, configuration.data, optionContext, sample) ?? [];
  return (
    <SettingSelect
      id={id}
      label={spec.label}
      value={value}
      onChange={onChange}
      onBlur={onBlur}
      options={options}
      loading={configuration.isPending}
    />
  );
}
