import React from 'react';

export function Field({label,children}:{label:string;children:React.ReactNode}) {
  const id=React.useId();
  return <label className="field"><span id={id}>{label}</span>{React.isValidElement(children)?
    React.cloneElement(children as React.ReactElement<any>,{'aria-labelledby':id}):children}</label>;
}
