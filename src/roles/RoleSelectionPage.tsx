import { useRef, useState } from 'react';
import { ChevronRight, Moped, UserRound } from 'lucide-react';
import { Link } from 'react-router-dom';
import { Language, Logo } from '../Auth';
import { useLocale } from '../locale';
import type { Language as LanguageCode, Role } from '../auth/mobile';
import { roleLoginPath } from './paths';
import './role-selection.css';

const artPath = '/assets/role-selection';
const cards = {
  user: {
    label: { en: 'User', hi: 'यूज़र', gu: 'યુઝર' },
    description: 'Book rides, send parcels and track everything.',
    image: 'user-card',
    icon: UserRound,
  },
  driver: {
    label: { en: 'Rider', hi: 'राइडर', gu: 'રાઇડર' },
    description: 'Accept ride and delivery requests, earn on the go.',
    image: 'rider-card',
    icon: Moped,
  },
} as const;

function RoleSelectionCard({ role, language }: { role: Role; language: LanguageCode }) {
  const t = useLocale();
  const { label, description, image, icon: Icon } = cards[role];
  return <Link className={`role-card role-card--${role}`} to={roleLoginPath[role]}
    aria-label={t(role === 'user' ? 'Continue as User' : 'Continue as Rider')}
    aria-describedby={`role-description-${role}`}>
    <div className="role-card-copy">
      <span className="role-card-icon"><Icon aria-hidden="true" /></span>
      <h2>{t('Continue as')} <strong>{label[language] ?? label.en}</strong></h2>
      <p id={`role-description-${role}`}>{t(description)}</p>
    </div>
    <span className="role-card-arrow"><ChevronRight aria-hidden="true" /></span>
    <img className="role-card-art" src={`${artPath}/${image}.webp`} alt="" />
  </Link>;
}

function AnimatedCityScene() {
  return <div className="role-scene" aria-hidden="true">
    <div className="role-scene-road">
      <img className="role-scene-background" src={`${artPath}/city.webp`} alt="" />
      <img className="role-scene-vehicle role-scene-car" src={`${artPath}/road-car.webp`} alt="" />
      <img className="role-scene-vehicle role-scene-rider" src={`${artPath}/road-rider.webp`} alt="" />
    </div>
  </div>;
}

const legalCopy = {
  terms: 'This development portal is for evaluating GoCity booking and driver workflows. Use demo account details and sample bookings.',
  privacy: 'GoCity requests location access when you use a location feature. Use sample contact and document details in this development portal.',
} as const;

type PageProps = {
  language: LanguageCode;
  setLanguage: (language: LanguageCode) => void;
};

export function RoleSelectionPage({ language, setLanguage }: PageProps) {
  const t = useLocale();
  const dialog = useRef<HTMLDialogElement>(null);
  const [legal, setLegal] = useState<keyof typeof legalCopy>('terms');
  const [headingStart, headingEnd] = t('How do you want to use {brand}?').split('{brand}');

  function showLegal(tab: keyof typeof legalCopy) {
    setLegal(tab);
    dialog.current?.showModal();
  }

  return <main className="role-page">
    <div className="role-content">
      <header className="role-header">
        <Logo />
        <h1>{headingStart}<em>GoCity Cruiser</em>{headingEnd}</h1>
        <p>{t('Choose your role to continue')}</p>
      </header>
      <nav className="role-cards" aria-label={t('Account type')}>
        <RoleSelectionCard role="user" language={language} />
        <RoleSelectionCard role="driver" language={language} />
      </nav>
    </div>
    <AnimatedCityScene />
    <footer className="role-footer">
      <span>© {new Date().getFullYear()} CITY MOBILITY TECH LLP</span>
      <div className="role-footer-links">
        <Language value={language} onChange={setLanguage} />
        <button type="button" onClick={() => showLegal('terms')}>{t('Terms')}</button>
        <button type="button" onClick={() => showLegal('privacy')}>{t('Privacy policy')}</button>
        <Link to="/admin/login">{t('Admin sign-in')}</Link>
      </div>
    </footer>
    <dialog ref={dialog} className="legal-dialog" aria-labelledby="role-legal-title">
      <h2 id="role-legal-title">{t(legal === 'terms' ? 'Terms' : 'Privacy policy')}</h2>
      <p>{t(legalCopy[legal])}</p>
      <form method="dialog"><button className="btn primary">{t('Close')}</button></form>
    </dialog>
  </main>;
}
