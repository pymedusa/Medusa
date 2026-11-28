import { useState } from 'react';
import { useForm } from '@tanstack/react-form';
import { z } from 'zod';
import { clearSession,sessionToken,webRoot } from '../../lib/api';
import { Button } from '../../components/Button';
const schema=z.object({username:z.string().min(1,'Enter your username'),password:z.string().min(1,'Enter your password')});
export function LoginPage(){
  const [error,setError]=useState('');
  const form=useForm({defaultValues:{username:'',password:''},validators:{onSubmit:schema},onSubmit:async({value})=>{
    setError('');
    try {
      await fetch(`${webRoot}/login`,{method:'POST',credentials:'same-origin',body:new URLSearchParams({...value,remember_me:'1'})});
      clearSession();await sessionToken();
      window.location.assign(`${webRoot}/library`);
    } catch {setError('Unable to sign in. Check your username and password.');}
  }});
  return <main className="login-page"><form className="panel" onSubmit={e=>{e.preventDefault();void form.handleSubmit();}}><p className="eyebrow">MEDUSA</p><h1>Welcome back</h1><p className="muted">Sign in to your TV library.</p>{(['username','password'] as const).map(name=><form.Field key={name} name={name}>{field=><div className="field"><label htmlFor={name}>{name==='username'?'Username':'Password'}</label><input id={name} autoComplete={name==='username'?'username':'current-password'} type={name==='password'?'password':'text'} value={field.state.value} onChange={e=>field.handleChange(e.target.value)} onBlur={field.handleBlur} required/></div>}</form.Field>)}{error&&<p role="alert" className="error">{error}</p>}<form.Subscribe selector={state=>state.isSubmitting}>{pending=><Button type="submit" disabled={pending}>{pending?'Signing in…':'Sign in'}</Button>}</form.Subscribe></form></main>;
}
