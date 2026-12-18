# PriorAuth Intelligence: user guide (accounts)

For everyone who signs in to PriorAuth Intelligence. The first part is for every user. The
**For admins** part covers the Users and Audit log screens. All names in the pictures are
made up, as is all data in the app.

PriorAuth Intelligence is administrative support only: it prepares prior-authorization
packets for a person to check. It never decides medical necessity and never sends anything to a
payer.

## Your role

Your role decides what you see. You cannot change your own role; ask an admin.

| Role | You can |
|---|---|
| **Viewer** | Read cases, reviews, packets and the Evaluation page. No New case, no decision buttons. |
| **Reviewer** | Everything a viewer can, plus add cases, run preparation, approve, reject or request changes, and ask the review chat. |
| **Admin** | Everything a reviewer can, plus the Admin area: Users and Audit log. |

A viewer's menu has no **New case**, and the case page explains why the decision buttons are
missing:

![Cases list as a viewer: no New case in the menu](user-guide/viewer-dashboard.png)

## Getting your account

Nobody can sign up alone. An admin invites you, and you get a link by email, or from the admin
in person when email is off.

1. Open the link. It works **once**, for 72 hours.
2. Check the welcome line: it shows your name and your **username**. You sign in with the
   username, not your email.
3. Choose a password and type it twice. The ticks under the field turn green as the rules are
   met: at least 15 characters, no username or name in it. A few unrelated words work well.
   Common and leaked passwords are refused when you submit; the form then says why.
4. **Create account**. You land on the sign-in page with your username filled in. You are not
   signed in automatically.

![Set up your account page](user-guide/invite-accept.png)

"This invite link is not valid any more." means it was used already, expired, or replaced by a newer invite.
Ask your admin for a new one.

## Signing in and out

Go to the app's address and sign in with your username and password.

![Sign-in page](user-guide/sign-in.png)

- **"Username or password is incorrect"** is the only error the page gives, on purpose. After
  10 wrong passwords in a row your account is locked for 15 minutes, and the message stays the
  same. Wait, use **Forgot password?**, or ask an admin to unlock you.
- **"Your session has ended. Please sign in again."** means your session was closed: you changed
  your password, someone used **Sign out everywhere**, an admin changed your role or disabled
  you, or 12 hours have passed since you signed in.
- To sign out, open the menu with your initials (top right) → **Sign out**.

Activity is recorded: every sign-in, account change and case decision is in the audit log.

## Forgot your password

1. On the sign-in page, **Forgot password?**.
2. Type your username or email → **Send reset link**. The page always gives the same answer, whether or not an
   account matched, so nobody can use it to find out who has an account.
3. Open the link in the email. It works **once**, for 30 minutes; only the newest link works.
4. Choose a new password as above → **Set new password**. You go to the sign-in page ("Your
   password was changed."), and every other device you were signed in on is signed out.

![Forgot password: the answer after sending](user-guide/forgot-password-sent.png)

![Choose a new password page](user-guide/reset-password.png)

No email on your account, or none arrives (check spam)? Ask an admin to send you a reset link.
Nobody, an admin included, can see or set your password.

## My account

Menu with your initials → **My account**.

![My account page](user-guide/my-account.png)

- **Profile:** change your **display name** (shown in the menu, on approvals and in the audit
  log) → **Save name**. Username, role and email are changed only by an admin.
- **Password:** your current password, then the new one twice → **Change password**. Every
  device, this one too, is signed out; sign in again with the new password. You also get a
  "password changed" email: if you did not do it, tell an admin at once.
- **Sessions:** when and from which address you last signed in. If that was not you, or you left
  a session open on a shared or lost device, use **Sign out everywhere**, then change your
  password.

## For admins

The **Admin** group in the menu (Users, Audit log) appears only for admins. Step-by-step
procedures for unusual cases (no admin can sign in, rotating keys) are in the
[accounts runbook](runbooks/accounts.md).

### Users

Admin → **Users** lists every account: name and username, role, status, last sign-in. Search by
name, username or email; filter by role and status (deleted accounts appear only when the status
filter asks for them). Each row's **⋯** menu offers the actions that row's status allows.

![Users list](user-guide/admin-users.png)

Statuses: **Active**; **Invited** (has not set a password yet; shows when the link expires);
**Disabled** (cannot sign in until enabled); **Deleted** (final). **Locked** appears next to the
status after too many wrong passwords.

### Invite someone

1. **Invite user**.
2. Display name, username (permanent: it can never be changed or used again), email, role.
   The hint under Role says what that role can do.
3. **Send invite**.

![Invite a user dialog](user-guide/admin-invite-dialog.png)

The next window says whether the email went out, and shows the **one-time link** once, with
**Copy link**. If no email was sent, give the person the link yourself, through a channel only
they read. Once you close the window the link cannot be shown again; make a new one from the
person's page (**New invite link**), which stops the old one.

![Invite created, with the one-time link (hidden here)](user-guide/admin-invite-link.png)

### One person's page

Click a name in the list.

![User detail page](user-guide/admin-user-detail.png)

- **Profile:** username, email, when created and by whom, last sign-in, password changed,
  failed sign-ins and whether the account is locked.
- **Access → Role:** choose a role → **Save role**. The person is signed out everywhere and gets
  the new role at the next sign-in.
- **Access → Actions** (only those the status allows):
  - **Send password reset link:** a 30-minute link, emailed or shown to you once.
  - **Unlock:** clears a lock after too many wrong passwords.
  - **Sign out everywhere:** ends every session; the account stays active.
  - **Disable** / **Enable:** blocks or restores sign-in; cases and approvals are untouched.
  - **Delete account…:** final; you must type the username to confirm. The password and email
    are erased, the username is never reused, and approvals the person made stay on their cases
    as "username (account closed)".
- **Recent activity:** the latest audit entries by or about this person; **View all** opens the
  audit log filtered to them.

Every action asks first, naming the person:

![Confirm dialog before disabling an account](user-guide/admin-confirm-disable.png)

You cannot change your own role, sign yourself out everywhere from here, or disable or delete
yourself. Nobody can demote, disable or delete the **last active admin**: make another admin
first.

### Audit log

Admin → **Audit log**: who did what, to whom and when. Entries cannot be edited or deleted.

![Audit log](user-guide/admin-audit.png)

- Filters: **From** and **To** days, **Who** (username), **Action**, **Target** (username or case)
  → **Apply**. They stay in the address, so a copied link shows the same view.
- Times are in your browser's time zone (named in the column header). Newest first, 50 a page.
- Click a row to see its details. Passwords, links, notes, chat and document text are never
  recorded.
- `system:cli` in **Who** means the command line was used by someone with database access, for
  example to create the first admin or to unlock an admin (see the runbook).
- **Export CSV** downloads the current filter (up to 10 000 rows). The export itself is
  recorded in the log.
