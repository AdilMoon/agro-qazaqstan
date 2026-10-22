import {Cloud} from 'lucide-react';
import type {Lang} from './i18n';
import './runtimeNotice.css';

export default function RuntimeNotice({lang,uploadMb}:{lang:Lang;uploadMb:number}){
  const text={
    kk:['Бұлттық оқу нұсқасы',`Файл: ${uploadMb} МБ дейін · шағын аумақтарды талдау · деректер PostgreSQL-де сақталады`],
    ru:['Учебная облачная версия',`Файл: до ${uploadMb} МБ · анализ небольших участков · данные сохраняются в PostgreSQL`],
    en:['Educational cloud edition',`Files up to ${uploadMb} MB · small-area analysis · data persists in PostgreSQL`]
  }[lang];
  return <aside className="runtime-notice" aria-label={text[0]}><Cloud size={17}/><strong>{text[0]}</strong><span>{text[1]}</span></aside>;
}
