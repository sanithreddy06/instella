import { useState } from 'react';
import { Check, Copy } from 'lucide-react';
import { Button, Dialog, Input, Notice } from './ui';

export interface InviteLinkInfo { email: string; link: string }

/** Pulls the test-mode sign-in link out of an invite or resend response (absent when real email is set up). */
export const inviteFrom = (email: string, r: unknown): InviteLinkInfo | null => {
  const link = (r as { invite_link?: string } | null)?.invite_link;
  return link ? { email, link } : null;
};

/** Shows a fresh invitation link to copy and share. Only used in test mode, where no real email is sent. */
export function InviteLinkDialog({ invite, onClose }: { invite: InviteLinkInfo | null; onClose: () => void }) {
  const [copied, setCopied] = useState(false);
  if (!invite) return null;
  const copy = async () => {
    try { await navigator.clipboard.writeText(invite.link); setCopied(true); setTimeout(() => setCopied(false), 2000); }
    catch { /* clipboard blocked: the link is selectable */ }
  };
  return (
    <Dialog open onClose={onClose} title="Invitation ready" description={`Send this sign-in link to ${invite.email}. They open it, set a password and they're in.`}
      footer={<Button variant="primary" onClick={onClose}>Done</Button>}>
      <div className="space-y-4">
        <div className="flex flex-col gap-2 sm:flex-row">
          <Input readOnly value={invite.link} onFocus={(e) => e.currentTarget.select()} aria-label="Invitation link" className="font-mono text-[12px]" />
          <Button onClick={copy} icon={copied ? <Check size={14} /> : <Copy size={14} />}>{copied ? 'Copied' : 'Copy link'}</Button>
        </div>
        <Notice tone="info" title="Test mode">No real email is sent while testing, so share this link yourself. It works once and expires after a few days.</Notice>
      </div>
    </Dialog>
  );
}
