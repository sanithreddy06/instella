import { ReactNode, useEffect, useState } from 'react';
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import {
  Bell, Briefcase, Building2, ClipboardList, FlagTriangleRight, GraduationCap, HeartHandshake,
  KeyRound, LayoutGrid, LifeBuoy, ListChecks, LogOut, Menu as MenuIcon, Moon, ScrollText,
  CalendarDays, Heart, Rocket, Settings, Sparkles, Sun, Target, Users, X, Network, Compass, type LucideIcon,
} from 'lucide-react';
import { useAuth, Role } from '../lib/auth';
import { api } from '../lib/api';
import type { NotificationInbox } from '../types/api';
import { getTheme, setTheme } from '../lib/theme';
import { relTime, ROLE_LABEL } from '../lib/format';
import { Avatar, cx, IconButton, Menu, MenuItem } from './ui';
import { InstellaMark, InstellaWordmark, BRAND } from './brand';
import { LegalLinks } from './legal';
import { AssistantLauncher } from './assistant';

export { InstellaMark as AcedraMark };


/** `match` lists extra path prefixes that keep the item highlighted (pages grouped under one entry); `badge` names a live count. */
interface NavItem { to: string; label: string; icon: ReactNode; module?: string; end?: boolean; adminOnly?: boolean; match?: string[]; badge?: 'onboarding' }
const I = (Icon: LucideIcon) => <Icon size={16} strokeWidth={1.75} />;

export function navFor(role: Role): { section?: string; items: NavItem[] }[] {
  switch (role) {
    case 'student':
      return [{ items: [
        { to: '/app', label: 'Overview', icon: I(LayoutGrid), end: true },
        { to: '/app/academics', label: 'Academics', icon: I(GraduationCap) },
        { to: '/app/support', label: 'Support & alerts', icon: I(LifeBuoy), module: 'risk_identification' },
        { to: '/app/plan', label: 'My plan', icon: I(ListChecks), module: 'recommendations' },
        { to: '/app/career', label: 'Career readiness', icon: I(Compass), module: 'placement_readiness' },
        { to: '/app/assistant', label: 'Instella Assistant', icon: I(Sparkles) },
        { to: '/app/saathi', label: 'Saathi', icon: I(Heart) },
      ] }];
    case 'faculty':
      return [{ items: [
        { to: '/app', label: 'Overview', icon: I(LayoutGrid), end: true },
        { to: '/app/attendance', label: 'Attendance', icon: I(Users) },
        { to: '/app/students', label: 'My students', icon: I(Users) },
        { to: '/app/alerts', label: 'Early alerts', icon: I(FlagTriangleRight), module: 'risk_identification' },
        { to: '/app/interventions', label: 'Interventions', icon: I(HeartHandshake), module: 'interventions' },
        { to: '/app/assistant', label: 'Instella Assistant', icon: I(Sparkles) },
      ] }];
    case 'mentor':
      // Mentor: four places. Alerts and support cases share one section (tabs).
      return [{ items: [
        { to: '/app', label: 'Home', icon: I(LayoutGrid), end: true },
        { to: '/app/students', label: 'My mentees', icon: I(Users) },
        { to: '/app/alerts', label: 'Alerts & support', icon: I(FlagTriangleRight), module: 'risk_identification', match: ['/app/interventions'] },
        { to: '/app/assistant', label: 'Instella Assistant', icon: I(Sparkles) },
      ] }];
    case 'placement_officer':
      return [{ items: [
        { to: '/app', label: 'Overview', icon: I(LayoutGrid), end: true },
        { to: '/app/readiness', label: 'Student readiness', icon: I(Target), module: 'placement_readiness' },
        { to: '/app/opportunities', label: 'Opportunities', icon: I(Briefcase), module: 'placement_readiness' },
        { to: '/app/applications', label: 'Applications', icon: I(ClipboardList), module: 'placement_readiness' },
        { to: '/app/roles', label: 'Career roles', icon: I(Network), module: 'placement_readiness' },
        { to: '/app/assistant', label: 'Instella Assistant', icon: I(Sparkles) },
      ] }];
    case 'admin':
      // University administrator: six destinations. Related screens are tabs inside them (see SECTION_TABS):
      // Alerts holds interventions; People holds mentor assignments and bulk import; Settings holds the rest.
      return [{ items: [
        { to: '/app', label: 'Home', icon: I(LayoutGrid), end: true },
        { to: '/app/students', label: 'Students', icon: I(GraduationCap) },
        { to: '/app/alerts', label: 'Alerts & support', icon: I(FlagTriangleRight), module: 'risk_identification', match: ['/app/interventions'] },
        { to: '/app/people', label: 'People', icon: I(Users), match: ['/app/import', '/app/setup'] },
        { to: '/app/assistant', label: 'Instella Assistant', icon: I(Sparkles) },
        { to: '/app/settings', label: 'Settings', icon: I(Settings), match: ['/app/structure', '/app/rules', '/app/catalogue', '/app/documents', '/app/reports', '/app/audit'] },
      ] }];
    default:
      // Platform staff: five destinations. Related screens live as tabs inside them
      // (enquiries and website messages under Onboarding).
      return [
        { items: [
          { to: '/platform', label: 'Home', icon: I(LayoutGrid), end: true },
          { to: '/platform/onboarding', label: 'Onboarding', icon: I(Rocket), match: ['/platform/enquiries', '/platform/messages'], badge: 'onboarding' },
          { to: '/platform/universities', label: 'Universities', icon: I(Building2) },
          { to: '/platform/calendar', label: 'Calendar', icon: I(CalendarDays) },
          { to: '/platform/team', label: 'Team', icon: I(Users) },
          { to: '/platform/assistant', label: 'Instella Assistant', icon: I(Sparkles) },
          { to: '/platform/audit', label: 'Activity log', icon: I(ScrollText) },
        ] },
      ];
  }
}

/** Live counts for sidebar badges (platform staff only). Refreshed on navigation so they follow the user's actions. */
function useNavBadges(enabled: boolean) {
  const { pathname } = useLocation();
  const [counts, setCounts] = useState<Record<string, number>>({});
  useEffect(() => {
    if (!enabled) return;
    api.get<unknown[]>('/platform/onboarding')
      .then((list) => setCounts({ onboarding: list.length }))
      .catch(() => {});
  }, [enabled, pathname]);
  return counts;
}

function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  const { me, hasModule } = useAuth();
  const { pathname } = useLocation();
  const badges = useNavBadges(!!me?.is_platform);
  if (!me) return null;
  const groups = navFor(me.role);
  const uni = me.university;
  return (
    <nav aria-label="Main" className="flex h-full flex-col">
      <div className="kp-divider border-b border-line px-4 pb-4 pt-5">
        {uni ? (
          <div className="flex items-center gap-2.5">
            <InstellaMark />
            <div className="min-w-0 leading-tight">
              <div className="truncate text-[13.5px] font-semibold">{uni.short_name}</div>
              <div className="truncate text-[11.5px] text-muted">on {BRAND.name}</div>
            </div>
          </div>
        ) : (
          <Link to="/platform" className="block" aria-label="Instella home">
            <InstellaWordmark size={30} />
            <div className="kp-brand-sub mt-1.5 pl-[40px] text-[11.5px] text-muted">Super admin console</div>
          </Link>
        )}
      </div>
      <div className="flex-1 space-y-5 overflow-y-auto px-3 py-4">
        {groups.map((g, gi) => {
          const items = g.items.filter((i) => (!i.module || hasModule(i.module)) && (!i.adminOnly || me.role === 'platform_admin'));
          if (!items.length) return null;
          return (
            <div key={gi}>
              {g.section && <div className="px-2.5 pb-1 text-[11.5px] font-medium text-faint">{g.section}</div>}
              <ul className="space-y-0.5">
                {items.map((i) => {
                  const count = i.badge ? badges[i.badge] : 0;
                  const grouped = i.match?.some((p) => pathname.startsWith(p));
                  return (
                    <li key={i.to}>
                      <NavLink to={i.to} end={i.end} onClick={onNavigate}
                        className={({ isActive }) => cx('flex items-center gap-2.5 rounded-lg px-3 py-2 text-[13.5px] transition-colors',
                          'kp-nav-link', (isActive || grouped) && 'kp-active font-semibold')}>
                        {i.icon}<span className="flex-1">{i.label}</span>
                        {count ? <span className="rounded-full bg-bronze px-1.5 text-[11px] font-semibold leading-[18px] text-white tnum" aria-label={`${count} in progress`}>{count}</span> : null}
                      </NavLink>
                    </li>
                  );
                })}
              </ul>
            </div>
          );
        })}
      </div>
      {uni?.is_synthetic && (
        <div className="mx-3 mb-3 rounded border border-line px-3 py-2 text-[11.5px] leading-snug text-muted">
          Demonstration workspace. All records are synthetic.
        </div>
      )}
    </nav>
  );
}

function NotificationMenu() {
  const { me } = useAuth();
  const [data, setData] = useState<NotificationInbox | null>(null);
  const load = () => { if (!me?.is_platform) api.get<NotificationInbox>('/notifications', { limit: 12 }).then(setData).catch(() => {}); };
  useEffect(load, [me]);
  if (me?.is_platform) return null;
  const unread = data?.unread_count || 0;
  return (
    <Menu width="w-80" trigger={(open, toggle) => (
      <button type="button" onClick={() => { toggle(); if (!open) load(); }} aria-label={`Notifications${unread ? `, ${unread} unread` : ''}`}
        className="relative inline-flex h-8 w-8 items-center justify-center rounded text-muted hover:bg-sunken hover:text-ink">
        <Bell size={16} strokeWidth={1.75} />
        {unread > 0 && <span className="absolute right-1.5 top-1.5 h-2 w-2 rounded-full bg-bronze ring-2 ring-paper" />}
      </button>
    )}>
      {(close) => (
        <div>
          <div className="flex items-center justify-between px-3 pb-2 pt-1.5">
            <span className="text-[13px] font-semibold">Notifications</span>
            {unread > 0 && <button className="text-[12px] text-forest hover:underline" onClick={async () => { await api.put('/notifications/read-all'); load(); }}>Mark all read</button>}
          </div>
          <div className="max-h-96 overflow-y-auto border-t border-line">
            {!data?.notifications?.length && <div className="px-3 py-6 text-center text-[13px] text-muted">You're all caught up.</div>}
            {data?.notifications?.map((n) => (
              <button key={n.id} type="button" className="block w-full border-b border-line px-3 py-2.5 text-left last:border-0 hover:bg-sunken"
                onClick={async () => { if (!n.is_read) await api.put(`/notifications/${n.id}/read`).catch(() => {}); load(); close(); }}>
                <div className="flex items-start gap-2">
                  {!n.is_read && <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-bronze" />}
                  <div className="min-w-0"><div className="text-[13px] font-medium text-ink">{n.title}</div>
                    <div className="line-clamp-2 text-[12.5px] text-muted">{n.message}</div>
                    <div className="mt-0.5 text-[11.5px] text-faint">{relTime(n.created_at)}</div></div>
                </div>
              </button>
            ))}
          </div>
        </div>
      )}
    </Menu>
  );
}

function UserMenu() {
  const { me, signOut } = useAuth();
  const nav = useNavigate();
  const [theme, setT] = useState(getTheme());
  if (!me) return null;
  return (
    <Menu width="w-64" trigger={(_, toggle) => (
      <button type="button" onClick={toggle} className="flex items-center gap-2 rounded py-1 pl-1 pr-2 hover:bg-sunken" aria-label="Account menu">
        <Avatar name={me.full_name} size={26} />
        <span className="hidden text-[13px] font-medium sm:inline">{me.full_name.replace(/\s*\[.*\]/, '')}</span>
      </button>
    )}>
      {(close) => (
        <>
          <div className="border-b border-line px-3 pb-2.5 pt-1.5">
            <div className="truncate text-[13px] font-medium">{me.full_name.replace(/\s*\[.*\]/, '')}</div>
            <div className="truncate text-[12px] text-muted">{me.email}</div>
            <div className="mt-1 text-[12px] text-faint">{ROLE_LABEL[me.role]}{me.university ? ` · ${me.university.short_name}` : ''}</div>
          </div>
          <div className="py-1">
            <MenuItem icon={theme === 'dark' ? <Sun size={14} /> : <Moon size={14} />} onClick={() => { const t = theme === 'dark' ? 'light' : 'dark'; setTheme(t); setT(t); }}>
              {theme === 'dark' ? 'Light appearance' : 'Dark appearance'}
            </MenuItem>
            <MenuItem icon={<KeyRound size={14} />} onClick={() => { close(); nav(me.is_platform ? '/platform/account' : '/app/account'); }}>Account & password</MenuItem>
            <MenuItem icon={<LogOut size={14} />} onClick={async () => { close(); await signOut(); nav('/login'); }}>Sign out</MenuItem>
          </div>
        </>
      )}
    </Menu>
  );
}

export function AppShell() {
  const [mobileOpen, setMobileOpen] = useState(false);
  const loc = useLocation();
  const { me } = useAuth();
  useEffect(() => setMobileOpen(false), [loc.pathname]);
  return (
    <div className={cx('min-h-screen bg-paper lg:grid lg:grid-cols-[232px_1fr]', me?.is_platform && 'theme-platform')}>
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-50 focus:rounded focus:bg-surface focus:px-3 focus:py-2">Skip to content</a>
      <aside className="kp-sidebar sticky top-0 hidden h-screen border-r border-line bg-surface lg:block"><Sidebar /></aside>
      {mobileOpen && (
        <div className="fixed inset-0 z-50 lg:hidden">
          <div className="absolute inset-0 bg-ink/30" onClick={() => setMobileOpen(false)} />
          <aside className="kp-sidebar animate-in absolute inset-y-0 left-0 w-72 border-r border-line bg-surface">
            <IconButton label="Close menu" className="absolute right-2 top-3" onClick={() => setMobileOpen(false)}><X size={16} /></IconButton>
            <Sidebar onNavigate={() => setMobileOpen(false)} />
          </aside>
        </div>
      )}
      <div className="min-w-0">
        <header className="sticky top-0 z-30 flex h-14 items-center gap-2 border-b border-line bg-surface/90 px-3 backdrop-blur sm:px-5">
          <IconButton label="Open menu" className="lg:hidden" onClick={() => setMobileOpen(true)}><MenuIcon size={18} /></IconButton>
          <Breadcrumbs />
          <div className="ml-auto flex items-center gap-1"><NotificationMenu /><UserMenu /></div>
        </header>
        <main id="main" key={loc.pathname} className="kp-rise mx-auto w-full max-w-content px-4 pb-24 pt-6 sm:px-6 lg:px-8">
          <Outlet />
        </main>
        <footer className="mx-auto w-full max-w-content border-t border-line px-4 pb-24 pt-5 sm:px-6 lg:px-8"><LegalLinks /></footer>
      </div>
      <AssistantLauncher hidden={mobileOpen} />
    </div>
  );
}

const CRUMB: Record<string, string> = {
  app: 'Home', platform: 'Home', academics: 'Academics', support: 'Support & alerts', plan: 'My plan', career: 'Career readiness',
  assistant: 'Instella Assistant', students: 'Students', alerts: 'Early alerts', interventions: 'Support cases', people: 'People',
  structure: 'Departments & subjects', import: 'Import marks & attendance', setup: 'Set up university', rules: 'Alert rules', catalogue: 'Recommendations',
  documents: 'Knowledge base', reports: 'Reports', audit: 'Activity log', settings: 'Settings', readiness: 'Student readiness',
  opportunities: 'Opportunities', applications: 'Applications', roles: 'Career roles', enquiries: 'Enquiries',
  universities: 'Universities', team: 'Team', account: 'Account',
  legal: 'Legal documents', saathi: 'Saathi', messages: 'Website messages', onboarding: 'Onboarding', new: 'New', calendar: 'Calendar',
};
function Breadcrumbs() {
  const parts = useLocation().pathname.split('/').filter(Boolean);
  if (parts.length <= 1) return null;
  return (
    <nav aria-label="Breadcrumb" className="min-w-0 truncate text-[13px] text-muted">
      {parts.map((p, i) => {
        const to = '/' + parts.slice(0, i + 1).join('/');
        const label = CRUMB[p] || (/^\d+$/.test(p) ? 'Detail' : p);
        const last = i === parts.length - 1;
        return (
          <span key={to}>
            {i > 0 && <span className="mx-1.5 text-faint">/</span>}
            {last ? <span className="text-ink">{label}</span> : <Link to={to} className="hover:text-ink">{label}</Link>}
          </span>
        );
      })}
    </nav>
  );
}

/** Tabs that join related platform screens under one sidebar entry. Each tab is a real route, so links and back/forward still work. */
type SectionTab = { to: string; label: string; adminOnly?: boolean; module?: string };
const SECTION_TABS: Record<'onboarding' | 'alerts' | 'people' | 'settings', SectionTab[]> = {
  onboarding: [{ to: '/platform/onboarding', label: 'In progress' }, { to: '/platform/enquiries', label: 'All enquiries' }, { to: '/platform/messages', label: 'Website messages' }],
  alerts: [{ to: '/app/alerts', label: 'Early alerts', module: 'risk_identification' }, { to: '/app/interventions', label: 'Support cases', module: 'interventions' }],
  people: [{ to: '/app/people', label: 'People' }, { to: '/app/setup', label: 'Set up university' }, { to: '/app/import', label: 'Import marks & attendance' }],
  settings: [
    { to: '/app/settings', label: 'University' }, { to: '/app/structure', label: 'Departments & subjects' },
    { to: '/app/rules', label: 'Alert rules', module: 'risk_identification' }, { to: '/app/catalogue', label: 'Recommendations', module: 'recommendations' },
    { to: '/app/documents', label: 'Knowledge base', module: 'ai_assistant' }, { to: '/app/reports', label: 'Reports' }, { to: '/app/audit', label: 'Activity log' },
  ],
};
/** University sections are grouped only for administrators; other roles reach these pages directly. */
export function SectionTabs({ section }: { section: keyof typeof SECTION_TABS }) {
  const { me, hasModule } = useAuth();
  const allowed = section === 'onboarding' || me?.role === 'admin' || (section === 'alerts' && (me?.role === 'mentor' || me?.role === 'faculty'));
  if (!allowed) return null;
  const tabs = SECTION_TABS[section].filter((t) => (!t.adminOnly || me?.role === 'platform_admin') && (!t.module || hasModule(t.module)));
  if (tabs.length < 2) return null;
  return (
    <div role="tablist" className="mb-6 inline-flex flex-wrap gap-1 rounded-xl border border-line bg-surface p-1 shadow-card">
      {tabs.map((t) => (
        <NavLink key={t.to} to={t.to} role="tab" end
          className={({ isActive }) => cx('rounded-lg px-3.5 py-1.5 text-[13px] font-medium transition-colors',
            isActive ? 'bg-forest text-on-forest' : 'text-muted hover:bg-sunken hover:text-ink')}>
          {t.label}
        </NavLink>
      ))}
    </div>
  );
}

export function PageHeader({ title, lede, actions, meta }: { title: ReactNode; lede?: ReactNode; actions?: ReactNode; meta?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
      <div className="min-w-0 max-w-prose">
        {meta && <div className="mb-1.5 text-[12.5px] text-muted">{meta}</div>}
        <h1 className="page-title">{title}</h1>
        {lede && <p className="mt-1.5 text-[14px] text-muted">{lede}</p>}
      </div>
      {actions && <div className="flex shrink-0 flex-wrap gap-2">{actions}</div>}
    </div>
  );
}

export { Sparkles };
