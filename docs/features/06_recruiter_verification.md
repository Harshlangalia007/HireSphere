# Feature 06 — Recruiter Verification & LinkedIn OIDC Integration

- **Feature ID**: `06`
- **Status**: `COMPLETED`
- **Spec File**: `docs/features/06_recruiter_verification.md`
- **Dependencies**: Feature 04 (`COMPLETED`), Feature 05 (`COMPLETED`)

---

## 1. Feature Objective

Implement the two-step **Recruiter Verification & LinkedIn OIDC Integration** workflow cleanly and honestly:
1. Allow recruiters to connect (and reconnect) their LinkedIn account via **Sign In with LinkedIn using OpenID Connect (OIDC)** (`openid`, `profile`, `email`) to verify their LinkedIn member identity (`linkedin_member_id`, `linkedin_status`, `linkedin_connected_at`).
2. Provide an **Admin Recruiter Verification Queue** where administrators review LinkedIn-connected recruiters, inspect company/domain evidence, and approve (`VERIFIED` / `APPROVED`) or reject (`REJECTED`) employment claims—never faking LinkedIn employment data.

---

## 2. Scope

### In Scope
- **LinkedIn OIDC Client (`apps/accounts/linkedin.py`)** using Python `requests`:
  - Loads `LINKEDIN_CLIENT_ID`, `LINKEDIN_CLIENT_SECRET`, and optional `LINKEDIN_REDIRECT_URI` from `.env` via `config/settings.py`.
  - Uses standard OIDC scopes (`openid profile email`) and `GET https://api.linkedin.com/v2/userinfo` (`sub`, `name`, `email`, `email_verified`).
  - Handles missing credentials, user cancellation/denial, CSRF `state` mismatch, duplicate `linkedin_member_id` conflicts, and network/API failures gracefully.
- **Recruiter LinkedIn Connect & Callback endpoints**:
  - `POST /accounts/recruiter/linkedin/connect/`
  - `GET /accounts/recruiter/linkedin/callback/`
- **Recruiter Dashboard Updates (`templates/accounts/recruiter_dashboard.html`)**:
  - Always provides a `"Connect LinkedIn"` / `"Reconnect LinkedIn"` button (even when already `CONNECTED`) plus `linkedin_connected_at` display and clear configuration warnings when `.env` credentials are unset.
- **Admin Recruiter Verification Queue (`/accounts/admin/recruiters/`)**:
  - Lists employment claims with recruiter email, LinkedIn connection status, `linkedin_member_id`, company link, claimed employer name, and automatic **work email domain match** indicator (`user.email` domain vs. `company.website` domain).
  - `POST /accounts/admin/recruiters/employments/<int:employment_id>/review/`:
    - Admin can **Approve** (`VERIFIED`) a claim once `recruiter.linkedin_status == 'CONNECTED'` (blocking approval if LinkedIn is not connected yet) and **Reject** (`REJECTED`) at any time.
    - Updates `recruiter_employments` (`verification_status`, `checked_at`, `verified_at`) and recalculates `recruiter.approval_status` inside `transaction.atomic()`.
- **Job-Posting Gate Helpers (`apps/accounts/verification.py`)**:
  - `can_post_internal_jobs(user)` and `get_verified_companies(recruiter)` for Feature 07 (`Internal Job Management`).
- Explicit SQL queries in `docs/sql/06_recruiter_verification_queries.sql`.

### Out of Scope
- Claiming standard LinkedIn OIDC returns current employer/positions (not exposed by OIDC; documented honestly).
- Full Admin moderation dashboard for users/categories/sources (Feature 15, which will link into this verification queue).
- Internal job creation/management itself (Feature 07).

---

## 3. Functional Requirements

1. **FR-6.1 (LinkedIn OIDC Initiation & Always-Available Reconnect)**:
   - Logged-in `RECRUITER` users can initiate or re-run LinkedIn OAuth via CSRF-protected `POST /accounts/recruiter/linkedin/connect/` regardless of whether `linkedin_status` is `NOT_CONNECTED`, `FAILED`, or already `CONNECTED`.
   - Generates cryptographic `state` (`secrets.token_urlsafe(32)`) stored in `request.session["linkedin_oauth_state"]` and redirects to `https://www.linkedin.com/oauth/v2/authorization` with `scope=openid profile email`.
   - If `LINKEDIN_CLIENT_ID` or `LINKEDIN_CLIENT_SECRET` is unset in `.env`, the dashboard disables the button with a clear setup notice and `POST /connect/` returns a warning without crashing.
2. **FR-6.2 (OAuth Callback & Identity Recording)**:
   - `/accounts/recruiter/linkedin/callback/` verifies `state` against session (popped on first check).
   - If `?error=...` is present (e.g., `user_cancelled_login`, `access_denied`), sets `linkedin_status = 'FAILED'` and shows a friendly retry message.
   - Exchanges `code` at `POST https://www.linkedin.com/oauth/v2/accessToken` (`timeout=10`) and calls `GET https://api.linkedin.com/v2/userinfo` (`timeout=10`).
   - Validates `sub` is non-empty and not already bound to another `Recruiter` (`linkedin_member_id` `UNIQUE` constraint).
   - Updates `linkedin_member_id = sub`, `linkedin_status = 'CONNECTED'`, and `linkedin_connected_at = timezone.now()`, leaving `approval_status` and `verification_status` unchanged (`PENDING` until Admin review).
3. **FR-6.3 (Admin Verification Queue & Approval Rules)**:
   - `ADMIN` users view employment claims at `/accounts/admin/recruiters/` with filter tabs (`PENDING`, `VERIFIED`, `REJECTED`, `ALL`) and a domain-match signal (`MATCH`, `MISMATCH`, `N/A`).
   - Approving an employment claim **requires** `recruiter.linkedin_status == 'CONNECTED'` (if `NOT_CONNECTED` or `FAILED`, approval is blocked with a clear error message).
   - Approving sets `verification_status = 'VERIFIED'`, `checked_at = now`, `verified_at = now`, and `recruiter.approval_status = 'APPROVED'`.
   - Rejecting is allowed at any time and sets `verification_status = 'REJECTED'`, `checked_at = now`, `verified_at = None`, recalculating `recruiter.approval_status`:
     - Any remaining `VERIFIED` claim -> `'APPROVED'`
     - Else any `PENDING` claim -> `'PENDING'`
     - Else -> `'REJECTED'`
4. **FR-6.4 (Job-Posting Gate Helper)**:
   - `can_post_internal_jobs(user)` returns `True` only if `user.is_recruiter`, `user.is_active`, `recruiter.approval_status == 'APPROVED'`, and at least one `RecruiterEmployment` on an `ACTIVE` company is `VERIFIED`.

---

## 4. User Stories

- **As a recruiter**, I want to connect (and reconnect) my LinkedIn account via OIDC so my LinkedIn identity is verified before Admin approval.
- **As a recruiter**, if I cancel LinkedIn login or encounter an error, I want a clear `FAILED` status and the ability to retry immediately.
- **As an administrator**, I want to review pending recruiter claims alongside their LinkedIn connection status and work-email domain match, and approve only after LinkedIn is connected.

---

## 5. Expected User Interface

- **Recruiter Dashboard (`templates/accounts/recruiter_dashboard.html`)**:
  - Summary cards for `Approval Status` and `LinkedIn Connection` (`NOT_CONNECTED` / `CONNECTED` / `FAILED`, plus `linkedin_connected_at`).
  - Active `POST` form button: `"Connect LinkedIn"` (`NOT_CONNECTED`), `"Retry LinkedIn Connection"` (`FAILED`), or `"Reconnect LinkedIn"` (`CONNECTED`).
  - Clear disabled state + setup note when `.env` LinkedIn credentials are not configured.
- **Navbar (`templates/base/_navbar.html`)**:
  - For `ADMIN` users: `"Recruiter Verification"` link pointing to `/accounts/admin/recruiters/`.
- **Admin Verification Queue (`templates/accounts/admin_recruiter_verification.html`)**:
  - Filter tabs (`Pending`, `Verified`, `Rejected`, `All`) and table with Recruiter Email, LinkedIn Status, `linkedin_member_id`, Company link, Claimed Employer Name, Domain Match badge, Status, and `Approve` / `Reject` `POST` buttons (`Approve` disabled if LinkedIn is not `CONNECTED`).

---

## 6. Backend Logic

1. **Settings (`config/settings.py`) & `.env.example`**:
   - `LINKEDIN_CLIENT_ID`, `LINKEDIN_CLIENT_SECRET`, `LINKEDIN_REDIRECT_URI` (optional).
2. **LinkedIn OIDC Client (`apps/accounts/linkedin.py`)**:
   - `is_linkedin_configured()`
   - `build_linkedin_authorization_url(redirect_uri, state)` (`scope="openid profile email"`)
   - `exchange_code_for_token(code, redirect_uri)`
   - `fetch_linkedin_userinfo(access_token)`
3. **Verification Helpers (`apps/accounts/verification.py`)**:
   - `check_email_domain_match(user_email, company_website)` -> `"MATCH"`, `"MISMATCH"`, `"N/A"`
   - `recalculate_recruiter_approval_status(recruiter)`
   - `can_post_internal_jobs(user)` & `get_verified_companies(recruiter)`
4. **Views (`apps/accounts/views.py`)**:
   - `LinkedInConnectView` (`RECRUITER`, `POST`)
   - `LinkedInCallbackView` (`RECRUITER`, `GET`)
   - `AdminRecruiterVerificationListView` (`ADMIN`, `GET`)
   - `AdminEmploymentReviewView` (`ADMIN`, `POST`, `transaction.atomic()` + `select_for_update()`)

---

## 7. Database Tables Involved

| Table | Role in Feature 06 | Schema Change Needed? |
|---|---|---|
| `recruiters` | Updates `linkedin_member_id`, `linkedin_status`, `linkedin_connected_at`, `approval_status` | **No** |
| `recruiter_employments` | Updates `verification_status`, `checked_at`, `verified_at` | **No** |
| `companies` | Provides `company_name` and `website` for domain-match signal | **No** |
| `users` | Provides recruiter `email` and `ADMIN` / `RECRUITER` authorization | **No** |

---

## 8. Relationships and Constraints

- `recruiters.linkedin_member_id`: `UNIQUE` constraint prevents one LinkedIn account from verifying multiple recruiters.
- `recruiters.linkedin_status`: `ENUM('NOT_CONNECTED', 'CONNECTED', 'FAILED')`.
- `recruiters.approval_status`: `ENUM('PENDING', 'APPROVED', 'REJECTED')`.
- `recruiter_employments.verification_status`: `ENUM('PENDING', 'VERIFIED', 'REJECTED')`.
- Multi-table updates (`recruiter_employments` + `recruiters`) run inside `transaction.atomic()`.

---

## 9. URLs and Views Expected

| URL Pattern | Name | View | Access |
|---|---|---|---|
| `/accounts/recruiter/linkedin/connect/` | `accounts:linkedin_connect` | `LinkedInConnectView` | `RECRUITER` only (`POST`) |
| `/accounts/recruiter/linkedin/callback/` | `accounts:linkedin_callback` | `LinkedInCallbackView` | `RECRUITER` only (`GET`) |
| `/accounts/admin/recruiters/` | `accounts:admin_recruiter_verification` | `AdminRecruiterVerificationListView` | `ADMIN` only |
| `/accounts/admin/recruiters/employments/<int:employment_id>/review/` | `accounts:admin_employment_review` | `AdminEmploymentReviewView` | `ADMIN` only (`POST`) |

---

## 10. Forms and Validation Rules

- **OAuth Callback Query Validation**:
  - `state` must match `session["linkedin_oauth_state"]` (popped on check).
  - `?error=...` sets `linkedin_status = 'FAILED'` and displays a safe message.
  - Non-empty `code` required for token exchange.
- **Admin Review Validation**:
  - `POST` `action` must be `"approve"` or `"reject"`.
  - `"approve"` requires `recruiter.linkedin_status == 'CONNECTED'`.

---

## 11. Security Considerations

- **OAuth CSRF Protection**: Cryptographic random `state` stored in server-side Django session.
- **Secret Protection**: `LINKEDIN_CLIENT_SECRET` and access tokens are never stored in the DB, logged, or rendered in templates.
- **No Fake Employment Verification**: LinkedIn OIDC only verifies LinkedIn identity (`CONNECTED`); Admin explicitly approves employment claims.
- **Duplicate LinkedIn Member Guard**: Prevents assigning an already-claimed `linkedin_member_id` to a second recruiter (`linkedin_status = 'FAILED'`).
- **RBAC & CSRF**: All state-changing routes require `POST` + `{% csrf_token %}` + `RoleRequiredMixin`.

---

## 12. Edge Cases

1. **Missing `.env` LinkedIn Credentials**: Dashboard shows setup notice and disables button; `POST /connect/` redirects with warning.
2. **User Cancels LinkedIn Login (`?error=access_denied`)**: Sets `linkedin_status = 'FAILED'`, allows retry via `"Retry LinkedIn Connection"`.
3. **Invalid/Missing OAuth `state`**: Rejected cleanly without changing `linkedin_member_id`.
4. **Network Timeout / HTTP Error**: Caught via `requests.RequestException`, sets `linkedin_status = 'FAILED'` without `500`.
5. **Same LinkedIn Account Connected to Another Recruiter**: Caught before saving, sets `linkedin_status = 'FAILED'`.
6. **Multiple Employments for One Recruiter**: Rejecting one claim preserves `APPROVED` if another `VERIFIED` claim still exists; rejecting the last `VERIFIED` claim recalculates `approval_status` to `PENDING` or `REJECTED`.

---

## 13. Dependencies

- Feature 02 (`User`, `RoleRequiredMixin`, sessions)
- Feature 04 (`Recruiter`, `RecruiterEmployment`, Recruiter Dashboard)
- Feature 05 (`Company`, `company_detail`)
- Python `requests` (installed in `.venv`)

---

## 14. Testing Scenarios

*(All LinkedIn HTTP requests in automated tests use `unittest.mock.patch` on `requests.post` / `requests.get`.)*

1. **LinkedIn OIDC Flow & Reconnect**:
   - Unconfigured `.env` credentials show disabled button and safe warning on `POST /connect/`.
   - Configured credentials allow `POST /connect/` when `NOT_CONNECTED`, `FAILED`, and `CONNECTED` (reconnect), redirecting to LinkedIn OIDC with `scope=openid profile email`.
   - Valid `state` + mocked token & `/v2/userinfo` updates `linkedin_member_id`, `linkedin_status = 'CONNECTED'`, `linkedin_connected_at`—while leaving `approval_status = 'PENDING'` and `verification_status = 'PENDING'`.
   - `?error=access_denied`, `state` mismatch, `requests.Timeout`, and duplicate `linkedin_member_id` all set `linkedin_status = 'FAILED'` safely.
   - Non-recruiters (`CANDIDATE`, `ADMIN`, anonymous) are blocked (`302`/`403`).
2. **Admin Verification Queue & Approval Gate**:
   - `CANDIDATE` and `RECRUITER` get `403` on admin verification routes.
   - Approving while `linkedin_status != 'CONNECTED'` is blocked cleanly (`verification_status` remains `PENDING`).
   - Approving after `linkedin_status == 'CONNECTED'` sets `VERIFIED`, `checked_at`, `verified_at`, and `recruiter.approval_status = 'APPROVED'`; `can_post_internal_jobs()` flips to `True`.
   - Rejecting updates `REJECTED` and recalculates `approval_status` across multiple claims accurately.
   - Domain-match helper reports `MATCH`, `MISMATCH`, and `N/A` accurately.

---

## 15. Acceptance Criteria

- [x] LinkedIn OIDC (`openid profile email` + `/v2/userinfo`) connect, reconnect, and callback flows work with CSRF `state` validation and graceful error handling.
- [x] Connected LinkedIn sets `linkedin_member_id`, `linkedin_status = 'CONNECTED'`, and `linkedin_connected_at` without faking employment approval.
- [x] Admin Verification Queue requires `linkedin_status == 'CONNECTED'` to approve employment claims, supports rejecting claims anytime, and displays email-domain match signals.
- [x] `can_post_internal_jobs(user)` accurately enforces `APPROVED` + `VERIFIED` employment on an `ACTIVE` company.
- [x] `docs/sql/06_recruiter_verification_queries.sql` documents explicit MariaDB verification audit queries.
- [x] All Feature 06 automated tests pass against MariaDB (`test_hiresphere`).
- [x] `docs/FEATURE_ROADMAP.md` is updated and changes are committed cleanly to Git.

---

## 16. Files Expected to be Created or Modified

### Created
- `apps/accounts/linkedin.py` (LinkedIn OIDC client helpers & `LinkedInOAuthError`)
- `apps/accounts/verification.py` (domain match, approval recalculation, `can_post_internal_jobs`, `get_verified_companies`)
- `templates/accounts/admin_recruiter_verification.html`
- `docs/sql/06_recruiter_verification_queries.sql`

### Modified
- `config/settings.py` (load `LINKEDIN_CLIENT_ID`, `LINKEDIN_CLIENT_SECRET`, `LINKEDIN_REDIRECT_URI`)
- `.env.example` (document optional `LINKEDIN_REDIRECT_URI`)
- `apps/accounts/views.py` (add `LinkedInConnectView`, `LinkedInCallbackView`, `AdminRecruiterVerificationListView`, `AdminEmploymentReviewView`)
- `apps/accounts/urls.py` (add LinkedIn OIDC & admin verification routes)
- `apps/accounts/tests.py` (add Feature 06 test suite)
- `templates/accounts/recruiter_dashboard.html` (enable `"Connect / Reconnect LinkedIn"` button & `linkedin_connected_at` display)
- `templates/base/_navbar.html` (add `"Recruiter Verification"` link for `ADMIN`)
- `docs/FEATURE_ROADMAP.md` (update Feature 06 status)

---

## Approved Design Decisions (Ready for Implementation Approval)

1. **Standard LinkedIn OIDC + Admin Approval**: Approved — uses standard OIDC (`openid profile email` -> `/v2/userinfo`) to verify recruiter identity (`linkedin_status = 'CONNECTED'`), requires LinkedIn connected before Admin can approve employment claims, and never fakes LinkedIn employment data.
2. **Always Allow Reconnect**: Approved — Recruiters can always click `"Reconnect LinkedIn"` even when already `CONNECTED`.
