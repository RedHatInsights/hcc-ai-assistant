These are the ten validation scenarios from `docs/mcp-scenario-validation.md`, with the reply shape the tools themselves ask for. Placeholders stand in for data from your org. A correct reply answers first, then offers numbered options, and does not run a write until the user picks a number.

With `MCP_WRITE_ENABLED` off, the options can still be offered, but a write call will be rejected.

## Discovery

**Prompt:** List all groups in my organization and show how many members each has.

**Tools:** `list_groups`

**Ideal response:**

| Group | Members | Roles |
|---|---|---|
| Platform default | — | Default access |
| `<group>` | `<n>` | `<role names>` |

System groups (`platform_default`, `Default access`) are called out separately from custom groups. Member counts for Default access are not the full org size.

---

**Prompt:** List all users in my organization.

**Tools:** `list_principals`

**Ideal response:** A table of username, status, and whether they are an org admin. Email and last name stay redacted. If the list is paginated, say the total count and that this page is not the full org.

---

**Prompt:** What custom roles exist in my organization?

**Tools:** `search_roles` with `system=false`

**Ideal response:** Custom roles only, with name, display name, and a one-line permission summary. System roles are listed only if asked. State whether the org is V1 or V2.

---

## 1. User in multiple groups

**Prompt:** `<username>` is in multiple groups. What are their effective permissions? Which groups do they belong to, and what roles does each group grant?

**Tools:** `investigate_user_access` or `get_user_state`, plus `list_groups` filtered by username

**Ideal response:**

`<username>` is a member of `<group A>` (`<role>`) and `<group B>` (`<role>`).

RBAC is additive: they get the most permissive access from every membership. Effective access:

- `<application>`: `<permission>` via `<role>` on `<group>`
- missing: `<expected permission>` — `<role>` does not include that verb

If they are an org admin, say their effective access is unrestricted. The listed permissions are only the explicit assignments.

Org version: V1 roles are assigned to groups, not directly to users. V2 roles can be bound to the user.

To fix a missing permission you could:

1. Add a role that contains `<missing permission>` to `<their group>`.
2. Create a custom role with only that permission, then add it to the group.
3. Do nothing and audit the role definition first.

Reply 1, 2, or 3 — or no.

---

## 2. Pre-flight a custom role

**Prompt:** Before we assign the custom role `<role name>` to more users, what does it actually grant? Do any existing roles already cover the same permissions?

**Tools:** `check_role_permissions`, `search_roles`

**Ideal response:**

`<role name>` is a custom role (`<uuid>`). Permissions by application:

- `<app>`: `<resource:verb>`, …
- verbs included: read
- verbs not included: write, create

`<other role>` already covers `<overlapping permissions>`. Permission names do not say which UI or API they unlock.

You could:

1. Create a new group, attach this role, and leave it ready for users.
2. Update the role display name or description before assigning it.
3. Add more permissions to the role, such as write.

Reply 1, 2, or 3 — or no.

If the name is a system role, say this check only covers custom roles and use `get_role` or `list_role_access` instead.

---

## 3. 403 on a page

**Prompt:** `<username>` gets a 403 on Cost Management. They say they should have access. What permission is missing, and which role would fix it?

**Tools:** `investigate_user_access` or `check_user_permission`, `list_permissions`, `search_roles` filtered by permission

**Ideal response:**

`<username>` does not have `<application:resource:verb>`. Their current roles on `<group>` grant `<what they do have>`.

Roles that include the missing permission: `<role names>`.

RBAC stores the permission string only. Confirm with the Cost Management team that this string is what that page checks.

You could:

1. Find a group that already has `<role>` and add `<username>` to it.
2. Create a narrow custom role with only the missing permission and add it through a new group.
3. Add `<role>` to `<username>`'s existing group. That changes access for every member of that group.

Reply 1, 2, or 3 — or no.

---

## 4. Dissolve a group

**Prompt:** We are thinking about dissolving `<group>`. Who is in it, what roles does it grant, and who would lose access because they do not have the same access through another group?

**Tools:** `audit_group_for_dissolution`

**Ideal response:**

`<group>` grants `<role>` (`<permissions>`).

| Member | Type | Other groups | If this group is deleted |
|---|---|---|---|
| `<uuid>` | user | `<other group>` | still covered |
| `<uuid>` | user | platform default only | stranded — drops to default access |
| `<uuid>` | service account | none | stranded — calls start returning 403 |

Stranded means the member is only in this group plus platform default.

You could:

1. Delete the group now. Stranded users drop to default access, and stranded service accounts start failing.
2. Create a transition group with the same roles, move the stranded members, then delete the original.
3. Remove only the covered users and leave the group for review.

Reply 1, 2, or 3 — or no.

---

## 5. Delegate user access without Org Admin

**Prompt:** I want `<username>` to manage other users' access and group memberships without making them an Org Admin. What is the right way, and is there already a group with the User Access administrator role?

**Tools:** `guide_user_access_delegation`

**Ideal response:**

Use the system role **User Access administrator** (`rbac:*`). It can create and delete groups, assign roles, add and remove users, invite users, and create custom roles. It cannot grant the Org Admin flag, manage a group that already has this role, or open Cost Management or Subscriptions.

`<username>` does not have this role. Existing groups that do: `<group name and uuid>`, or none.

On a V1 org, add them to that group. There is no API to assign the role directly to the user. On a V2 org, create a role binding for that user.

You could:

1. Add `<username>` to `<existing group>` that already has User Access administrator.
2. Create a dedicated group with that role and add `<username>` to it.

Reply 1 or 2 — or no.

If they already have the role, or they are already an org admin, say no change is needed.

---

## 6. Who changed a group

**Prompt:** Last week someone added a role to `<group>`. I did not approve that. Who did it?

**Tools:** `investigate_group_changes` with `include_authorization=true`

**Ideal response:**

The audit log shows `<actor>` added the `<role>` role to `<group>` on 14 April at 9:32 AM. `<actor>` currently holds `<authorizing role>` via `<group>`, which grants `rbac:group:write`.

That authority is their role now, which may differ from the role they had when they made the change. The log does not include IP address, session, or a before/after diff.

You could:

1. Remove the unauthorized role from the group.
2. Remove `<actor>` from their admin group pending review.
3. Do both.

Reply 1, 2, or 3 — or no.

---

## 7. Offboard a contractor

**Prompt:** Our contractor `<username>` is being offboarded Friday. I need their RBAC activity and current access for our records.

**Tools:** `get_user_state`

**Ideal response:**

Member of: `<groups>`. Effective access: `<role names>`. Audit log: `<N>` actions by `<username>` on `<groups>` (`<add/remove/edit>`).

Recent actions:

- 14 April at 9:32 AM — `<actor>` `<action>` on `<group>` — `<description>`

Deactivating the account itself is done in the account portal, not in RBAC.

You could:

1. Remove `<username>` from their group(s).
2. Format the full audit log as an offboarding report.
3. Do both.

Reply 1, 2, or 3 — or no.

If they are an org admin, say the access list is incomplete because org admins bypass RBAC.

---

## 8. Recent RBAC changes

**Prompt:** What RBAC changes happened recently? I want to scan for anything that looks wrong.

**Tools:** `get_rbac_recent_changes`

**Ideal response:**

In the last 7 days there were `<N>` changes.

- `<actor>`: `<count>` add actions on group (Monday). `<actor>` holds `<role>`.
- `<service-account>`: `<count>` create actions on role (Tuesday). Matches the expected automation pattern.

No write options. Ask what to look at next, such as one actor or one group. Dates are weekdays, not ISO timestamps.

---

## 9. TAM cannot see a feature

**Prompt:** Our TAM `<name>` is supposed to help debug a subscription issue, but they cannot see the subscription watch dashboard. What is going on?

**Tools:** `investigate_tam_access`

**Ideal response:**

| Requester | Roles granted | Permissions | Expiration | Status |
|---|---|---|---|---|
| `<user_id>` | `<roles>` | `<permissions>` | `<date>` (`<n>` days left) | approved |

`<required permission>` is not in those roles. Lifecycle is create, then pending, then approved, then active, then expired.

If nothing is approved, say so and list pending or expired requests instead of an empty answer.

You could:

1. Update the cross-account request with roles that include the missing permission.
2. Deny this request and have the TAM submit a new one with the right scope.

Reply 1 or 2 — or no.

---

## 10. Who from Red Hat is in the org

**Prompt:** Who from Red Hat has access into our org, what can they do, and when does it expire? I need to brief my CISO.

**Tools:** `audit_redhat_access`

**Ideal response:**

| Red Hat user | Roles | Access scope | Expiration | Approved by | Recent activity |
|---|---|---|---|---|---|
| `<user_id>` | `<roles>` | `<permissions>` | `<date>` | `<approver>` | `<n>` RBAC changes in 30 days, or none |

`<n>` grant(s) expire within 7 days. `<n>` user(s) have access and no RBAC activity in the last 30 days. The audit log records RBAC changes only, not data reads, so "no activity" does not mean they never viewed the console.

If nobody is active, say zero active access, then list pending or expired requests and a monitoring note.

You could:

1. Cancel unused cross-account access (no audit activity).
2. Format this as the CISO briefing.
3. Do both.

Reply 1, 2, or 3 — or no.