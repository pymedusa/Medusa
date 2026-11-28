import { Outlet, useRouterState } from '@tanstack/react-router';
import { Suspense, useState } from 'react';
import { BookOpen, CalendarDays, History, Settings, Activity, Menu, SunMoon, LogOut, ListChecks, Plus } from 'lucide-react';
import { useLiveEvents } from '../lib/use-live-events';
import { webRoot } from '../lib/api';
import { AppLink } from './AppLink';
const navigation=[['/library','Library',BookOpen],['/add-shows','Add shows',Plus],['/schedule','Schedule',CalendarDays],['/history','History',History],['/downloads','Downloads',Activity],['/manage','Manage',ListChecks],['/config','Settings',Settings]] as const;
export function AppShell(){
  const [menuOpen,setMenuOpen]=useState(false);
  const {connected,notice}=useLiveEvents();
  const pathname=useRouterState({select:state=>state.location.pathname});
  function toggleTheme(){const dark=document.documentElement.dataset.theme==='dark'||(!document.documentElement.dataset.theme&&matchMedia('(prefers-color-scheme: dark)').matches);const next=dark?'light':'dark';document.documentElement.dataset.theme=next;localStorage.setItem('medusa-theme',next);}
  return <div className="app-shell"><a className="skip-link" href="#main">Skip to content</a><header className="app-header"><AppLink href="/library" className="brand"><img src={`${webRoot}/images/ico/favicon-64.png`} alt=""/>MEDUSA</AppLink><button className="icon-button mobile-menu" type="button" aria-label="Toggle navigation" aria-expanded={menuOpen} onClick={()=>setMenuOpen(!menuOpen)}><Menu/></button><div className="header-status"><span className={connected?'connection online':'connection'}>{connected?'Live updates':'Reconnecting'}</span><button type="button" className="icon-button" aria-label="Switch color theme" onClick={toggleTheme}><SunMoon/></button><a href={`${webRoot}/logout`} className="icon-button" aria-label="Sign out"><LogOut/></a></div></header><aside className={`sidebar ${menuOpen?'is-open':''}`}><nav aria-label="Main navigation">{navigation.map(([href,label,Icon])=><AppLink key={href} href={href} className={pathname.startsWith(href)?'nav-link active':'nav-link'} onClick={()=>setMenuOpen(false)}><Icon size={19}/>{label}</AppLink>)}</nav><nav className="secondary-nav" aria-label="System navigation"><AppLink href="/recommended">Discover shows</AppLink><AppLink href="/postprocess">Post-processing</AppLink><AppLink href="/status">System status</AppLink><AppLink href="/logs">Logs</AppLink><a href={`${webRoot}/docs`}>API documentation</a></nav><p className="sidebar-note">Your shows. Your library.</p></aside><main id="main" className="page" tabIndex={-1}>{notice&&<output className="notice">{notice}</output>}<Suspense fallback={<output>Loading page…</output>}><Outlet/></Suspense></main></div>;
}
