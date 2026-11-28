export type SettingsTab = { id: string; title: string };
export const settingsTabs: Record<string, SettingsTab[]> = {
  general: [
    { id: "misc", title: "Misc" },
    { id: "interface", title: "Interface" },
    { id: "advanced-settings", title: "Advanced Settings" },
  ],
  anime: [
    { id: "anidb_settings", title: "AnimeDB Settings" },
    { id: "look_and_feel", title: "Look & Feel" },
  ],
  search: [
    { id: "episode-search", title: "Episode Search" },
    { id: "nzb-search", title: "NZB Search" },
    { id: "torrent-search", title: "Torrent Search" },
  ],
  providers: [
    { id: "provider_priorities", title: "Provider Priorities" },
    { id: "provider_options", title: "Provider Options & Feel" },
    { id: "custom_newznab_providers", title: "Configure Custom Newznab Providers" },
    { id: "custom_torrent_providers", title: "Configure Custom Torrent Providers" },
    { id: "custom_torznab_providers", title: "Configure Custom Torznab Providers" },
    { id: "custom_prowlarr_providers", title: "Configure Custom Prowlarr Providers" },
  ],
  postProcessing: [
    { id: "post_processing", title: "Post-Processing" },
    { id: "Episode Naming", title: "Episode Naming" },
    { id: "metadata", title: "Metadata" },
    { id: "guessit", title: "Guessit" },
  ],
  subtitles: [
    { id: "subtitles_search", title: "Subtitles Search" },
    { id: "subtitles_plugin", title: "Subtitles Plugin" },
    { id: "plugin_settings", title: "Plugin Settings" },
  ],
  notifications: [
    { id: "home-theater-nas", title: "Home Theater / NAS" },
    { id: "devices", title: "Devices" },
    { id: "social", title: "Social" },
  ],
  backuprestore: [
    { id: "backup", title: "Backup" },
    { id: "restore", title: "Restore" },
  ],
};
export const settingsTitles: Record<string, string> = {
  general: "General Configuration",
  anime: "Anime",
  search: "Search Settings",
  providers: "Search Providers",
  postProcessing: "Post-Processing",
  subtitles: "Subtitles",
  notifications: "Notifications",
  backuprestore: "Backup/Restore",
  info: "Medusa Configuration",
};
