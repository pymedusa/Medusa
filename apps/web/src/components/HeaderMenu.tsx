import type { ReactNode } from 'react';
import { AppLink } from './AppLink';
export function HeaderMenu({label,icon,items,active=false}:{label:string;icon?:ReactNode;items:readonly (readonly [string,string])[];active?:boolean}) {
 return <details className={`header-menu${active?' active':''}`}><summary aria-label={label}>{icon??label}<span className="caret"/></summary><ul>{items.map(([href,text])=><li key={href}><AppLink href={href} onClick={event=>event.currentTarget.closest('details')?.removeAttribute('open')}>{text}</AppLink></li>)}</ul></details>;
}
