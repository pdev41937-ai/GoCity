import { useRef, useState, type MouseEvent } from 'react';
import { ArrowRight } from 'lucide-react';
import { Link, useNavigate } from 'react-router-dom';
import { Language } from '../Auth';
import { useLocale } from '../locale';
import type { Language as LanguageCode, Role } from '../auth/mobile';
import { roleLoginPath } from './paths';
import './role-selection.css';

const artPath = '/assets/role-selection';
const cards = {
  user: {
    title: 'Continue as User',
    description: 'Book rides, send parcels and track everything.',
  },
  driver: {
    title: 'Continue as Rider',
    description: 'Accept ride and delivery requests, earn on the go.',
  },
} as const;

function RoleCardArtwork({ role }: { role: Role }) {
  return <div className="role-card-art" aria-hidden="true">
    {role === 'user' ? <>
      <img className="role-art-phone" src={`${artPath}/map-phone.webp`} width={319} height={460} alt="" />
      <img className="role-art-car" src={`${artPath}/white-car.webp`} width={500} height={281} alt="" />
      <img className="role-art-parcel" src={`${artPath}/parcel-box.webp`} width={280} height={248} alt="" />
    </> : <>
      <span className="role-art-motion" />
      <img className="role-art-rider" src={`${artPath}/delivery-rider.webp`} width={434} height={500} alt="" />
    </>}
  </div>;
}

function RoleSelectionCard({ role }: { role: Role }) {
  const t = useLocale();
  const navigate = useNavigate();
  const { title, description } = cards[role];
  const destination = roleLoginPath[role];

  function transitionToRole(event: MouseEvent<HTMLAnchorElement>) {
    if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.altKey || event.shiftKey ||
        !document.startViewTransition || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;

    const page = event.currentTarget.closest('.role-page');
    const container = page?.parentElement;
    if (!page || !container) return;

    event.preventDefault();
    document.startViewTransition(() => new Promise<void>(resolve => {
      // The router may commit asynchronously, so wait for the landing page to leave the DOM.
      const observer = new MutationObserver(() => {
        if (!page.isConnected) finish();
      });
      const timeout = window.setTimeout(finish, 350);
      function finish() {
        observer.disconnect();
        window.clearTimeout(timeout);
        resolve();
      }
      observer.observe(container, { childList: true });
      navigate(destination);
    }));
  }

  return <Link className={`role-card role-card--${role}`} to={destination} onClick={transitionToRole}
    aria-labelledby={`role-title-${role}`}
    aria-describedby={`role-description-${role}`}>
    <div className="role-card-copy">
      <h2 id={`role-title-${role}`}>{t(title)}</h2>
      <p id={`role-description-${role}`}>{t(description)}</p>
    </div>
    <span className="role-card-arrow" aria-hidden="true"><ArrowRight /></span>
    <RoleCardArtwork role={role} />
  </Link>;
}

function AnimatedCityScene() {
  return <div className="role-scene" aria-hidden="true">
    <img className="role-scene-skyline" src={`${artPath}/city-skyline.webp`} alt="" />
    <img className="role-scene-road" src={`${artPath}/city-road.webp`} alt="" />
    <img className="role-scene-vehicle role-scene-car" src={`${artPath}/road-car.webp`} alt="" />
    <img className="role-scene-vehicle role-scene-rider" src={`${artPath}/road-rider.webp`} alt="" />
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
        <img className="role-header-logo" src="/assets/gocity-logo-cropped.png"
          alt="GoCity Cruiser" width={339} height={255} />
        <h1>{headingStart}<em>GoCity Cruiser</em>{headingEnd}</h1>
        <p>{t('Choose your role to continue')}</p>
      </header>
      <nav className="role-cards" aria-label={t('Account type')}>
        <RoleSelectionCard role="user" />
        <RoleSelectionCard role="driver" />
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
