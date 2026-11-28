import { useRouterState } from '@tanstack/react-router';
import { useState } from 'react';
import { webRoot } from '../lib/api';
import { AppLink } from './AppLink';
import { HeaderMenu } from './HeaderMenu';
const shows=[['/home/','Show List'],['/addShows/','Add Shows'],['/addRecommended/','Add Recommended Shows'],['/home/postprocess/','Manual Post-Processing']] as const;
const manage=[['/manage/','Mass Update'],['/manage/changeIndexer/','Change Indexer'],['/manage/backlogOverview/','Backlog Overview'],['/manage/manageSearches/','Manage Searches'],['/manage/episodeStatuses/','Episode Status Management'],['/manage/failedDownloads/','Failed Downloads'],['/manage/subtitleMissed/','Missed Subtitle Management'],['/manage/massEdit/','Mass Edit']] as const;
const config=[['/config/','Help & Info'],['/config/general/','General'],['/config/backuprestore/','Backup & Restore'],['/config/search/','Search Settings'],['/config/providers/','Search Providers'],['/config/subtitles/','Subtitles Settings'],['/config/postProcessing/','Post-Processing'],['/config/notifications/','Notifications'],['/config/anime/','Anime']] as const;
const tools=[['/news/','News'],['/IRC/','IRC'],['/changes/','Changelog'],['/errorlogs/','View Errors'],['/errorlogs/viewlog/','View Log'],['/home/status/','Status'],['/home/restart/','Restart'],['/home/shutdown/','Shutdown'],['/home/update/','Update']] as const;
export function AppHeader(){
 const [open,setOpen]=useState(false);
 const path=useRouterState({select:state=>state.location.pathname});
 return <header className="app-header"><AppLink href="/home/" className="navbar-brand"><img src={`${webRoot}/images/medusa.png`} alt="Medusa"/></AppLink><button className="mobile-menu" type="button" aria-label="Toggle navigation" aria-expanded={open} onClick={()=>setOpen(!open)}>☰</button><nav aria-label="Main navigation" className={`main-nav${open?' is-open':''}`}><HeaderMenu label="Shows" items={shows} active={path.includes('/home')||path.includes('/add')}/><AppLink className={path.includes('/schedule')?'active':''} href="/schedule/">Schedule</AppLink><AppLink className={path.includes('/history')?'active':''} href="/history/">History</AppLink><HeaderMenu label="Manage" items={manage} active={path.includes('/manage')}/><HeaderMenu label="Config" icon={<img src={`${webRoot}/images/menu/system18.png`} alt="Config"/>} items={config} active={path.includes('/config')}/><HeaderMenu label="Tools" icon={<img src={`${webRoot}/images/menu/system18-2.png`} alt="Tools"/>} items={tools}/></nav></header>;
}
