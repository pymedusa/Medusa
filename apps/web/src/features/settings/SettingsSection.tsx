import type { ReactNode } from "react";
import { BackupRestore } from "./BackupRestore";
import { ConfigurationForm } from "./ConfigurationForm";
import { ConnectionTests } from "./ConnectionTests";
import { LibraryDefaults } from "./LibraryDefaults";
import { MetadataSettings } from "./MetadataSettings";
import { NamingPreview } from "./NamingPreview";
import { ProvidersPage } from "./ProvidersPage";
import { ProwlarrImport } from "./ProwlarrImport";
import { ServiceOrder } from "./ServiceOrder";
import { TraktConnection } from "./TraktConnection";
import { ShowNotifications } from "./ShowNotifications";
import { fields, getPath, mergeSections, type ConfigObject } from "./configuration";

export function SettingsSection({
  section,
  title,
  configuration,
}: {
  section: string;
  title: string;
  configuration: ConfigObject;
}) {
  const data = mergeSections(configuration);
  const specs = fields.filter(
    (spec) =>
      spec.section === section &&
      !["rootDirs", "showDefaults.quality", "subtitles.services"].includes(spec.path),
  );
  const before: Record<string, ReactNode> = {
    general: <LibraryDefaults config={data} constants={configuration.consts} />,
    backuprestore: <BackupRestore />,
    providers: <ProvidersPage />,
    subtitles: <ServiceOrder services={getPath(data, "subtitles.services")} />,
  };
  const after: Record<string, ReactNode> = {
    providers: <ProwlarrImport config={data} />,
    search: <ConnectionTests section={section} config={data} />,
    notifications: (
      <>
        <ConnectionTests section={section} config={data} />
        <TraktConnection />
        <ShowNotifications />
      </>
    ),
    postProcessing: (
      <>
        <NamingPreview config={data} />
        <MetadataSettings metadata={configuration.metadata} />
      </>
    ),
  };
  return (
    <>
      {before[section]}
      <ConfigurationForm key={section} title={title} data={data} specs={specs} />
      {after[section]}
    </>
  );
}
