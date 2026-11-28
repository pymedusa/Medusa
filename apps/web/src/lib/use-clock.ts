import { useEffect, useState } from 'react';
const formatter=new Intl.DateTimeFormat(undefined,{dateStyle:'short',timeStyle:'medium'});
export function useClock(){const [now,setNow]=useState('');useEffect(()=>{const update=()=>setNow(formatter.format(new Date()));update();const timer=setInterval(update,1000);return()=>clearInterval(timer);},[]);return now;}
