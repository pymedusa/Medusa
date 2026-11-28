import { lazy } from 'react';
import { useParams, useRouterState } from '@tanstack/react-router';
import { webRoot } from '../lib/api';
const LibraryPage=lazy(()=>import('../features/library/LibraryPage').then(module=>({default:module.LibraryPage})));
const ShowPage=lazy(()=>import('../features/library/ShowPage').then(module=>({default:module.ShowPage})));
const AddShowPage=lazy(()=>import('../features/library/AddShowPage').then(module=>({default:module.AddShowPage})));
const RecommendationsPage=lazy(()=>import('../features/library/RecommendationsPage').then(module=>({default:module.RecommendationsPage})));
const SearchPage=lazy(()=>import('../features/library/SearchPage').then(module=>({default:module.SearchPage})));
const RenamePage=lazy(()=>import('../features/library/RenamePage').then(module=>({default:module.RenamePage})));
const SettingsPage=lazy(()=>import('../features/settings/SettingsPage').then(module=>({default:module.SettingsPage})));
const ActivityPage=lazy(()=>import('../features/activity/ActivityPage').then(module=>({default:module.ActivityPage})));
const ManagementPage=lazy(()=>import('../features/management/ManagementPage').then(module=>({default:module.ManagementPage})));
const PostProcessPage=lazy(()=>import('../features/activity/PostProcessPage').then(module=>({default:module.PostProcessPage})));
const SystemPage=lazy(()=>import('../features/activity/SystemPage').then(module=>({default:module.SystemPage})));
const InfoPage=lazy(()=>import('../features/activity/InfoPage').then(module=>({default:module.InfoPage})));
import { NotFoundPage } from './NotFoundPage';
const management:Record<string,string>={changeIndexer:'change-indexer',backlogOverview:'backlog',episodeStatuses:'episode-status',failedDownloads:'failed-downloads',manageSearches:'searches',massEdit:'bulk-edit',subtitleMissed:'missing-subtitles'};
export function FeaturePage(){
 const location=useRouterState({select:state=>state.location});
 const params=useParams({strict:false}) as {slug?:string;section?:string};
 const path=(webRoot?location.pathname.slice(webRoot.length):location.pathname).replace(/\/$/,'')||'/';
 const parts=path.split('/').filter(Boolean);
 const query=new URLSearchParams(location.searchStr);
 const slug=params.slug??query.get('showslug')??query.get('showSlug')??query.get('indexerid')??'';
 if(path==='/'||path==='/home'||path==='/library') return <LibraryPage/>;
 if(parts[0]==='shows'){
  if(parts[2]==='search') return <SearchPage slug={slug}/>;
  if(parts[2]==='rename') return <RenamePage slug={slug}/>;
  return <ShowPage slug={slug} mode={parts[2]==='edit'?'edit':undefined}/>;
 }
 if(path==='/home/displayShow'||path==='/home/editShow') return <ShowPage slug={slug} mode={path.endsWith('editShow')?'edit':undefined}/>;
 if(path==='/home/snatchSelection') return <SearchPage slug={slug}/>;
 if(path==='/home/testRename') return <RenamePage slug={slug}/>;
 if(parts[0]==='add-shows'||parts[0]==='addShows') return <AddShowPage mode={parts[1]==='existing'||parts[1]==='existingShows'?'existing':undefined}/>;
 if(path==='/recommended'||path==='/addRecommended') return <RecommendationsPage/>;
 if(parts[0]==='config') return <SettingsPage section={parts[1]??'info'}/>;
 if(parts[0]==='manage') return <ManagementPage section={management[parts[1]]??parts[1]??'bulk-update'}/>;
 if(['schedule','history','downloads','logs','status'].includes(parts[0])) return <ActivityPage section={parts[0]}/>;
 if(parts[0]==='errorlogs') return <ActivityPage section="logs"/>;
 if(path==='/home/status') return <ActivityPage section="status"/>;
 if(path==='/postprocess'||path==='/home/postprocess') return <PostProcessPage/>;
 if(parts[0]==='system') return <SystemPage action={parts[1]}/>;
 if(['restart','shutdown','update'].includes(parts[1])&&parts[0]==='home') return <SystemPage action={parts[1]}/>;
 if(['news','changes','changelog','IRC'].includes(parts[0])) return <InfoPage section={parts[0]==='changes'?'changelog':parts[0]}/>;
 return <NotFoundPage/>;
}
