import { ApiKeyGeneration } from "./ApiKeyGeneration";
import { TwitterConnection } from "./TwitterConnection";
import { NmjDiscovery } from "./NmjDiscovery";
import { PushbulletDevices } from "./PushbulletDevices";
import type { ReactNode } from "react";
import { BackupRestore } from "./BackupRestore";
import { ConfigurationForm } from "./ConfigurationForm";
import { ConnectionTests } from "./ConnectionTests";
import { MetadataSettings } from "./MetadataSettings";
import { NamingPreview } from "./NamingPreview";
import { ProvidersPage } from "./ProvidersPage";
import { ProwlarrImport } from "./ProwlarrImport";
import { ServiceOrder } from "./ServiceOrder";
import { TraktConnection } from "./TraktConnection";
import { ShowNotifications } from "./ShowNotifications";
import { GuessitTest } from "./GuessitTest";
import { fields, getPath, mergeSections, type ConfigObject } from "./configuration";

export function SettingsSection({
  section,
  tab,
  title,
  configuration,
}: {
  section: string;
  tab: string;
  title: string;
  configuration: ConfigObject;
}) {
  const data = mergeSections(configuration);
  const specs = fields.filter(
    (spec) =>
      spec.section === section &&
      spec.tab === tab &&
      !["subtitles.services", "notifiers.pushbullet.device"].includes(spec.path),
  );
  const unique = `${section}/${tab}`;
  const before: Record<string, ReactNode> = {
    "backuprestore/backup": <BackupRestore mode="backup" />,
    "backuprestore/restore": <BackupRestore mode="restore" />,
    "subtitles/subtitles_plugin": <ServiceOrder services={getPath(data, "subtitles.services")} />,
    "postProcessing/metadata": <MetadataSettings metadata={configuration.metadata} />,
    "postProcessing/guessit": <GuessitTest />,
  };
  const after: Record<string, ReactNode> = {
    "general/interface": <ApiKeyGeneration />,
    "providers/custom_prowlarr_providers": <ProwlarrImport config={data} />,
    "search/nzb-search": <ConnectionTests section="search" tab={tab} config={data} />,
    "search/torrent-search": <ConnectionTests section="search" tab={tab} config={data} />,
    "notifications/home-theater-nas": (
      <>
        <ConnectionTests section="notifications" tab={tab} config={data} />
        <NmjDiscovery version={1} config={data} />
        <NmjDiscovery version={2} config={data} />
      </>
    ),
    "notifications/devices": (
      <>
        <ConnectionTests section="notifications" tab={tab} config={data} />
        <PushbulletDevices config={data} />
      </>
    ),
    "notifications/social": (
      <>
        <ConnectionTests section="notifications" tab={tab} config={data} />
        <TwitterConnection />
        <TraktConnection />
        <ShowNotifications />
      </>
    ),
  };
  return (
    <section id={tab}>
      {before[unique]}
      {section === "providers" && tab !== "custom_prowlarr_providers" && (
        <ProvidersPage key={tab} tab={tab} />
      )}
      {specs.length > 0 && (
        <ConfigurationForm
          key={unique}
          title={title}
          data={data}
          specs={specs}
          renderExtra={
            unique === "postProcessing/Episode Naming"
              ? (draft) => <NamingPreview config={draft} />
              : undefined
          }
        />
      )}
      {after[unique]}
    </section>
  );
}
