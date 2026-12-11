-- The schema of ITO Production Service Management on PostgreSQL, in its own schema (DATABASE_SCHEMA), applied by
-- bnp_shared.migrations. Lot 1 (10/12/2026): the socle. People, roles and the sealed journal keep the columns
-- bnp_shared.sql_access and sql_journal read. Only add in the files that follow.

CREATE TABLE audit_events (
    id serial NOT NULL,
    at timestamp NOT NULL,
    app_name text NOT NULL,
    actor text NOT NULL,
    action text NOT NULL,
    entity text NOT NULL,
    entity_id text NOT NULL,
    details text,
    CONSTRAINT audit_events_pkey PRIMARY KEY (id)
);
CREATE INDEX ix_audit_events_action ON audit_events (action);
CREATE INDEX ix_audit_events_actor ON audit_events (actor);
CREATE INDEX ix_audit_events_app_name ON audit_events (app_name);
CREATE INDEX ix_audit_events_at ON audit_events (at);
CREATE INDEX ix_audit_events_entity_id ON audit_events (entity_id);

CREATE TABLE psm_journal_seals (
    event_id integer NOT NULL,
    prev_hash varchar(64) NOT NULL,
    hash varchar(64) NOT NULL,
    CONSTRAINT psm_journal_seals_pkey PRIMARY KEY (event_id),
    CONSTRAINT psm_journal_seals_event_id_fkey FOREIGN KEY (event_id) REFERENCES audit_events(id)
);

CREATE TABLE psm_people (
    name text NOT NULL,
    login text NOT NULL,
    email text NOT NULL,
    active boolean NOT NULL,
    CONSTRAINT psm_people_pkey PRIMARY KEY (login)
);

CREATE TABLE psm_roles (
    id serial NOT NULL,
    role text NOT NULL,
    granted_by text NOT NULL,
    granted_at timestamp,
    login text NOT NULL,
    ended_at timestamp,
    CONSTRAINT psm_roles_login_role_key UNIQUE (login, role),
    CONSTRAINT psm_roles_pkey PRIMARY KEY (id),
    CONSTRAINT psm_roles_login_fkey FOREIGN KEY (login) REFERENCES psm_people(login)
);
CREATE INDEX ix_psm_roles_login ON psm_roles (login);

-- Droits partagés (bnp-shared 0.39.0, sql_access.People.ddl_droits): IA Project Hub gives and takes the roles through
-- /health/droits; every grant, change of perimeter and revoke is kept here (the perimeter in JSON)
CREATE TABLE psm_role_history (
    id bigserial PRIMARY KEY,
    login varchar(40) NOT NULL,
    role varchar(30) NOT NULL,
    perimeter text NOT NULL DEFAULT '{}',
    action varchar(10) NOT NULL,
    by_uid varchar(40) NOT NULL DEFAULT '',
    by_as varchar(20) NOT NULL DEFAULT '',
    at timestamp NOT NULL
);
CREATE INDEX psm_role_history_login ON psm_role_history (login);

CREATE TABLE psm_settings (
    key text NOT NULL,
    value text NOT NULL,
    updated_at timestamp,
    updated_by text NOT NULL,
    CONSTRAINT psm_settings_pkey PRIMARY KEY (key)
);

CREATE TABLE psm_user_prefs (
    id serial NOT NULL,
    login text NOT NULL,
    page text NOT NULL,
    value text NOT NULL,
    at timestamp NOT NULL,
    CONSTRAINT uq_psm_user_pref UNIQUE (login, page),
    CONSTRAINT psm_user_prefs_pkey PRIMARY KEY (id)
);

-- Every file loaded: its rows kept in Data Platform first (data_source, data_load), then loaded here
CREATE TABLE psm_loads (
    id serial NOT NULL,
    kind text NOT NULL,
    file_name text NOT NULL,
    loaded_at timestamp NOT NULL,
    loaded_by text NOT NULL,
    rows integer NOT NULL,
    journal_id integer NOT NULL,
    data_source text,
    data_load integer,
    data_withdraw_due boolean NOT NULL DEFAULT false,
    undone_at timestamp,
    undone_by text,
    CONSTRAINT psm_loads_pkey PRIMARY KEY (id)
);
CREATE INDEX ix_psm_loads_kind ON psm_loads (kind);

-- Lot 2 (10/12/2026): what the three files of the business bring. Every row carries its load: every load is kept
-- (the history), the screens read the last one not undone of its kind.

CREATE TABLE psm_load_notes (
    id serial NOT NULL,
    load_id integer NOT NULL,
    sheet text NOT NULL DEFAULT '',
    row_no integer NOT NULL DEFAULT 0,
    level text NOT NULL,
    text text NOT NULL,
    CONSTRAINT psm_load_notes_pkey PRIMARY KEY (id),
    CONSTRAINT psm_load_notes_load_id_fkey FOREIGN KEY (load_id) REFERENCES psm_loads(id)
);
CREATE INDEX ix_psm_load_notes_load_id ON psm_load_notes (load_id);

CREATE TABLE psm_entities (
    id serial NOT NULL,
    load_id integer NOT NULL,
    regent_code text NOT NULL,
    name text NOT NULL DEFAULT '',
    details text NOT NULL DEFAULT '{}',
    CONSTRAINT psm_entities_pkey PRIMARY KEY (id),
    CONSTRAINT psm_entities_load_id_fkey FOREIGN KEY (load_id) REFERENCES psm_loads(id)
);
CREATE INDEX ix_psm_entities_load_id ON psm_entities (load_id);

CREATE TABLE psm_services (
    id serial NOT NULL,
    load_id integer NOT NULL,
    row_no integer NOT NULL DEFAULT 0,
    code text NOT NULL,
    parent_code text NOT NULL DEFAULT '',
    reference text NOT NULL DEFAULT '',
    name text NOT NULL DEFAULT '',
    status text NOT NULL DEFAULT '',
    published boolean,
    updated_on date,
    domain text NOT NULL DEFAULT '',
    regions text NOT NULL DEFAULT '',
    regions_note text NOT NULL DEFAULT '',
    url text NOT NULL DEFAULT '',
    owner_name text NOT NULL DEFAULT '',
    owner_email text NOT NULL DEFAULT '',
    personal_data_role text NOT NULL DEFAULT '',
    allocation_key text NOT NULL DEFAULT '',
    unit text NOT NULL DEFAULT '',
    description text NOT NULL DEFAULT '',
    content text NOT NULL DEFAULT '',
    criticality text NOT NULL DEFAULT '',
    commitments text NOT NULL DEFAULT '',
    support text NOT NULL DEFAULT '',
    kpis text NOT NULL DEFAULT '[]',
    CONSTRAINT psm_services_pkey PRIMARY KEY (id),
    CONSTRAINT psm_services_load_id_fkey FOREIGN KEY (load_id) REFERENCES psm_loads(id)
);
CREATE INDEX ix_psm_services_load_id ON psm_services (load_id);

CREATE TABLE psm_contract_versions (
    id serial NOT NULL,
    load_id integer NOT NULL,
    row_no integer NOT NULL DEFAULT 0,
    contract_ref text NOT NULL,
    reference text NOT NULL,
    version_no integer,
    version_label text NOT NULL DEFAULT '',
    cluster text NOT NULL DEFAULT '',
    region text NOT NULL DEFAULT '',
    requirement text NOT NULL DEFAULT '',
    entity_status text NOT NULL DEFAULT '',
    follow_status text NOT NULL DEFAULT '',
    next_action text NOT NULL DEFAULT '',
    next_action_date text NOT NULL DEFAULT '',
    beneficiary_business text NOT NULL DEFAULT '',
    beneficiary_country text NOT NULL DEFAULT '',
    beneficiary_entity text NOT NULL DEFAULT '',
    beneficiary_code text NOT NULL DEFAULT '',
    provider_business text NOT NULL DEFAULT '',
    provider_country text NOT NULL DEFAULT '',
    provider_entity text NOT NULL DEFAULT '',
    provider_code text NOT NULL DEFAULT '',
    request_date date,
    request_id text NOT NULL DEFAULT '',
    draft_delivered_on date,
    draft_sent_on date,
    draft_signed_on date,
    fully_signed_on date,
    sprint text NOT NULL DEFAULT '',
    tool_b_reference text NOT NULL DEFAULT '',
    tool_c_reference text NOT NULL DEFAULT '',
    document_link text NOT NULL DEFAULT '',
    status text NOT NULL DEFAULT '',
    written_status text NOT NULL DEFAULT '',
    document_type text NOT NULL DEFAULT '',
    sent_on date,
    final_draft_on date,
    signed_by_beneficiary_on date,
    signed_by_provider_on date,
    last_updated_on date,
    services_start_on date,
    schedule_a boolean,
    schedule_b boolean,
    schedule_d boolean,
    CONSTRAINT psm_contract_versions_pkey PRIMARY KEY (id),
    CONSTRAINT psm_contract_versions_load_id_fkey FOREIGN KEY (load_id) REFERENCES psm_loads(id)
);
CREATE INDEX ix_psm_contract_versions_load_id ON psm_contract_versions (load_id);

CREATE TABLE psm_contract_services (
    id serial NOT NULL,
    load_id integer NOT NULL,
    version_id integer NOT NULL,
    position integer NOT NULL,
    service_code text NOT NULL DEFAULT '',
    service_text text NOT NULL,
    criticality text NOT NULL DEFAULT '',
    valid_from date,
    valid_to date,
    CONSTRAINT psm_contract_services_pkey PRIMARY KEY (id),
    CONSTRAINT psm_contract_services_load_id_fkey FOREIGN KEY (load_id) REFERENCES psm_loads(id),
    CONSTRAINT psm_contract_services_version_id_fkey FOREIGN KEY (version_id) REFERENCES psm_contract_versions(id)
);
CREATE INDEX ix_psm_contract_services_load_id ON psm_contract_services (load_id);
CREATE INDEX ix_psm_contract_services_version_id ON psm_contract_services (version_id);

CREATE TABLE psm_contract_chases (
    id serial NOT NULL,
    load_id integer NOT NULL,
    version_id integer NOT NULL,
    position integer NOT NULL,
    chased_on date NOT NULL,
    CONSTRAINT psm_contract_chases_pkey PRIMARY KEY (id),
    CONSTRAINT psm_contract_chases_load_id_fkey FOREIGN KEY (load_id) REFERENCES psm_loads(id),
    CONSTRAINT psm_contract_chases_version_id_fkey FOREIGN KEY (version_id) REFERENCES psm_contract_versions(id)
);
CREATE INDEX ix_psm_contract_chases_load_id ON psm_contract_chases (load_id);
CREATE INDEX ix_psm_contract_chases_version_id ON psm_contract_chases (version_id);

CREATE TABLE psm_contract_reviews (
    id serial NOT NULL,
    load_id integer NOT NULL,
    version_id integer NOT NULL,
    position integer NOT NULL,
    done text NOT NULL DEFAULT '',
    reviewed_on date,
    expires_on date,
    template_up_to_date text NOT NULL DEFAULT '',
    information_up_to_date text NOT NULL DEFAULT '',
    all_services_included text NOT NULL DEFAULT '',
    legal_constraint text NOT NULL DEFAULT '',
    conclusion text NOT NULL DEFAULT '',
    comment text NOT NULL DEFAULT '',
    CONSTRAINT psm_contract_reviews_pkey PRIMARY KEY (id),
    CONSTRAINT psm_contract_reviews_load_id_fkey FOREIGN KEY (load_id) REFERENCES psm_loads(id),
    CONSTRAINT psm_contract_reviews_version_id_fkey FOREIGN KEY (version_id) REFERENCES psm_contract_versions(id)
);
CREATE INDEX ix_psm_contract_reviews_load_id ON psm_contract_reviews (load_id);
CREATE INDEX ix_psm_contract_reviews_version_id ON psm_contract_reviews (version_id);

CREATE TABLE psm_budget_lines (
    id serial NOT NULL,
    load_id integer NOT NULL,
    row_no integer NOT NULL DEFAULT 0,
    line_id text NOT NULL DEFAULT '',
    year integer NOT NULL,
    category text NOT NULL,
    provider_code text NOT NULL DEFAULT '',
    recipient_code text NOT NULL DEFAULT '',
    beneficiary_code text NOT NULL DEFAULT '',
    beneficiary_given boolean NOT NULL DEFAULT false,
    recharge_model text NOT NULL DEFAULT '',
    provider_cluster text NOT NULL DEFAULT '',
    invoice_issuer text NOT NULL DEFAULT '',
    invoice_recipient text NOT NULL DEFAULT '',
    recipient_cluster text NOT NULL DEFAULT '',
    cost_nature text NOT NULL DEFAULT '',
    sold_type text NOT NULL DEFAULT '',
    recipient_region text NOT NULL DEFAULT '',
    beneficiary_cluster text NOT NULL DEFAULT '',
    beneficiary text NOT NULL DEFAULT '',
    country text NOT NULL DEFAULT '',
    domain text NOT NULL DEFAULT '',
    service_text text NOT NULL DEFAULT '',
    service_code text NOT NULL DEFAULT '',
    variant text NOT NULL DEFAULT '',
    project_code text NOT NULL DEFAULT '',
    project_name text NOT NULL DEFAULT '',
    volume double precision,
    unit text NOT NULL DEFAULT '',
    unit_cost double precision,
    initial_charge double precision,
    discount double precision,
    charge double precision,
    provider_cost_center text NOT NULL DEFAULT '',
    recipient_cost_center text NOT NULL DEFAULT '',
    comment text NOT NULL DEFAULT '',
    source text NOT NULL DEFAULT '',
    financial_update text NOT NULL DEFAULT '',
    declared_on date,
    to_declare boolean,
    control_comment text NOT NULL DEFAULT '',
    headcount boolean NOT NULL DEFAULT false,
    standard_cost double precision,
    derogation boolean NOT NULL DEFAULT false,
    derogation_reason text NOT NULL DEFAULT '',
    CONSTRAINT psm_budget_lines_pkey PRIMARY KEY (id),
    CONSTRAINT psm_budget_lines_load_id_fkey FOREIGN KEY (load_id) REFERENCES psm_loads(id)
);
CREATE INDEX ix_psm_budget_lines_load_id ON psm_budget_lines (load_id);


-- Lot 4 (10/12/2026): what is entered in the tool, kept apart from the loads

CREATE TABLE psm_declarations (
    id serial NOT NULL,
    year integer NOT NULL,
    category text NOT NULL,
    declared_on date NOT NULL,
    declared_by text NOT NULL,
    declared_at timestamp NOT NULL,
    CONSTRAINT psm_declarations_pkey PRIMARY KEY (id)
);

-- Lot 5 (10/12/2026): lines changed at once (a formula, a year prepared)
CREATE TABLE psm_budget_batches (
    id serial NOT NULL,
    year integer NOT NULL,
    category text NOT NULL,
    kind text NOT NULL DEFAULT 'formula',
    scope text NOT NULL DEFAULT '',
    rule text NOT NULL DEFAULT '{}',
    lines integer NOT NULL DEFAULT 0,
    before_total double precision NOT NULL DEFAULT 0,
    after_total double precision NOT NULL DEFAULT 0,
    requested_by text NOT NULL DEFAULT '',
    action text NOT NULL DEFAULT '',
    mail_link text NOT NULL DEFAULT '',
    by text NOT NULL,
    at timestamp NOT NULL,
    CONSTRAINT psm_budget_batches_pkey PRIMARY KEY (id)
);

CREATE TABLE psm_budget_changes (
    id serial NOT NULL,
    line_key text NOT NULL,
    year integer NOT NULL,
    category text NOT NULL,
    kind text NOT NULL DEFAULT 'edit',
    volume double precision,
    unit_cost double precision,
    base_volume double precision,
    base_unit_cost double precision,
    line text NOT NULL DEFAULT '{}',
    requested_by text NOT NULL DEFAULT '',
    action text NOT NULL DEFAULT '',
    mail_link text NOT NULL DEFAULT '',
    changed_by text NOT NULL,
    changed_at timestamp NOT NULL,
    dropped_by text,
    dropped_at timestamp,
    batch_id integer,
    CONSTRAINT psm_budget_changes_pkey PRIMARY KEY (id),
    CONSTRAINT psm_budget_changes_batch_id_fkey FOREIGN KEY (batch_id) REFERENCES psm_budget_batches (id)
);

CREATE INDEX ix_psm_budget_changes_line_key ON psm_budget_changes (line_key);

CREATE TABLE psm_derogation_events (
    id serial NOT NULL,
    line_key text NOT NULL,
    year integer NOT NULL,
    category text NOT NULL,
    event text NOT NULL,
    form text NOT NULL DEFAULT '',
    value double precision,
    reason text NOT NULL DEFAULT '',
    validated_by text NOT NULL DEFAULT '',
    requested_by text NOT NULL DEFAULT '',
    action text NOT NULL DEFAULT '',
    mail_link text NOT NULL DEFAULT '',
    by text NOT NULL,
    at timestamp NOT NULL,
    CONSTRAINT psm_derogation_events_pkey PRIMARY KEY (id)
);

CREATE INDEX ix_psm_derogation_events_line_key ON psm_derogation_events (line_key);

CREATE TABLE psm_tool_contracts (
    id serial NOT NULL,
    contract_ref text NOT NULL,
    reference text NOT NULL,
    request_type text NOT NULL DEFAULT '',
    beneficiary_code text NOT NULL DEFAULT '',
    beneficiary_entity text NOT NULL DEFAULT '',
    provider_code text NOT NULL DEFAULT '',
    provider_entity text NOT NULL DEFAULT '',
    region text NOT NULL DEFAULT '',
    document_type text NOT NULL DEFAULT '',
    document_link text NOT NULL DEFAULT '',
    comment text NOT NULL DEFAULT '',
    state text NOT NULL DEFAULT 'Draft',
    created_by text NOT NULL,
    created_at timestamp NOT NULL,
    validated_by text,
    validated_at timestamp,
    CONSTRAINT psm_tool_contracts_pkey PRIMARY KEY (id)
);

CREATE TABLE psm_tool_contract_services (
    id serial NOT NULL,
    contract_id integer NOT NULL,
    service_code text NOT NULL,
    service_text text NOT NULL DEFAULT '',
    criticality text NOT NULL DEFAULT '',
    valid_from date NOT NULL,
    valid_to date,
    added_by text NOT NULL,
    added_at timestamp NOT NULL,
    CONSTRAINT psm_tool_contract_services_pkey PRIMARY KEY (id),
    CONSTRAINT psm_tool_contract_services_contract_id_fkey FOREIGN KEY (contract_id) REFERENCES psm_tool_contracts(id)
);

CREATE INDEX ix_psm_tool_contract_services_contract_id ON psm_tool_contract_services (contract_id);

CREATE TABLE psm_contract_changes (
    id serial NOT NULL,
    contract_id integer NOT NULL,
    field text NOT NULL,
    before text NOT NULL DEFAULT '',
    after text NOT NULL DEFAULT '',
    requested_by text NOT NULL DEFAULT '',
    action text NOT NULL DEFAULT '',
    mail_link text NOT NULL DEFAULT '',
    changed_by text NOT NULL,
    changed_at timestamp NOT NULL,
    CONSTRAINT psm_contract_changes_pkey PRIMARY KEY (id),
    CONSTRAINT psm_contract_changes_contract_id_fkey FOREIGN KEY (contract_id) REFERENCES psm_tool_contracts(id)
);

CREATE INDEX ix_psm_contract_changes_contract_id ON psm_contract_changes (contract_id);

-- Lot 5 (10/12/2026): an Estimate as it stood on a day, read only
CREATE TABLE psm_snapshots (
    id serial NOT NULL,
    year integer NOT NULL,
    category text NOT NULL,
    name text NOT NULL DEFAULT '',
    taken_on date NOT NULL,
    lines integer NOT NULL DEFAULT 0,
    total double precision NOT NULL DEFAULT 0,
    taken_by text NOT NULL,
    taken_at timestamp NOT NULL,
    CONSTRAINT psm_snapshots_pkey PRIMARY KEY (id)
);

CREATE TABLE psm_snapshot_lines (
    id serial NOT NULL,
    snapshot_id integer NOT NULL,
    row_no integer NOT NULL DEFAULT 0,
    "row" text NOT NULL DEFAULT '{}',
    CONSTRAINT psm_snapshot_lines_pkey PRIMARY KEY (id),
    CONSTRAINT psm_snapshot_lines_snapshot_id_fkey FOREIGN KEY (snapshot_id) REFERENCES psm_snapshots (id)
);

CREATE INDEX ix_psm_snapshot_lines_snapshot_id ON psm_snapshot_lines (snapshot_id);

-- Lot 6 (10/12/2026): the recharges received from finance, loaded as they are
CREATE TABLE psm_recharges (
    id serial NOT NULL,
    load_id integer NOT NULL,
    row_no integer NOT NULL DEFAULT 0,
    year integer NOT NULL,
    category text NOT NULL,
    recipient_code text NOT NULL DEFAULT '',
    recipient text NOT NULL DEFAULT '',
    beneficiary_code text NOT NULL DEFAULT '',
    country text NOT NULL DEFAULT '',
    nature text NOT NULL DEFAULT '',
    reference text NOT NULL DEFAULT '',
    label text NOT NULL DEFAULT '',
    amount double precision NOT NULL DEFAULT 0,
    CONSTRAINT psm_recharges_pkey PRIMARY KEY (id),
    CONSTRAINT psm_recharges_load_id_fkey FOREIGN KEY (load_id) REFERENCES psm_loads (id)
);

CREATE INDEX ix_psm_recharges_load_id ON psm_recharges (load_id);

-- Lot 7 (10/12/2026): the alerts of the checks looked at
CREATE TABLE psm_check_reviews (
    id serial NOT NULL,
    year integer NOT NULL,
    category text NOT NULL,
    rule text NOT NULL,
    line_key text NOT NULL,
    said text NOT NULL DEFAULT '',
    note text NOT NULL DEFAULT '',
    by text NOT NULL,
    at timestamp NOT NULL,
    CONSTRAINT psm_check_reviews_pkey PRIMARY KEY (id)
);

-- Lot 8 (10/12/2026): the perimeter of a role, the service reviews of a contract, the common documents (links only)
CREATE TABLE psm_perimeters (
    id serial NOT NULL,
    login text NOT NULL,
    role text NOT NULL,
    dimension text NOT NULL,
    value text NOT NULL,
    CONSTRAINT psm_perimeters_pkey PRIMARY KEY (id)
);
CREATE INDEX ix_psm_perimeters_login ON psm_perimeters (login);

CREATE TABLE psm_service_reviews (
    id serial NOT NULL,
    contract_ref text NOT NULL,
    held_on date NOT NULL,
    title text NOT NULL DEFAULT '',
    deck_url text NOT NULL DEFAULT '',
    minutes_url text NOT NULL DEFAULT '',
    by text NOT NULL,
    at timestamp NOT NULL,
    CONSTRAINT psm_service_reviews_pkey PRIMARY KEY (id)
);

CREATE TABLE psm_common_documents (
    id serial NOT NULL,
    kind text NOT NULL,
    title text NOT NULL,
    url text NOT NULL,
    year integer,
    by text NOT NULL,
    at timestamp NOT NULL,
    CONSTRAINT psm_common_documents_pkey PRIMARY KEY (id)
);

-- Lot 9 (11/12/2026): the services of the catalogue changed or added in the tool, kept on top of the file loaded
CREATE TABLE psm_service_changes (
    id serial NOT NULL,
    code text NOT NULL,
    field text NOT NULL,
    before text NOT NULL DEFAULT '',
    after text NOT NULL DEFAULT '',
    base text NOT NULL DEFAULT '',
    requested_by text NOT NULL DEFAULT '',
    action text NOT NULL DEFAULT '',
    mail_link text NOT NULL DEFAULT '',
    changed_by text NOT NULL,
    changed_at timestamp NOT NULL,
    dropped_by text,
    dropped_at timestamp,
    CONSTRAINT psm_service_changes_pkey PRIMARY KEY (id)
);
CREATE INDEX ix_psm_service_changes_code ON psm_service_changes (code);

-- Lot 11 (11/12/2026): the fields the BPE adds to a contract or a line of budget, and their values
CREATE TABLE psm_custom_fields (
    id serial NOT NULL,
    target text NOT NULL,
    label text NOT NULL,
    kind text NOT NULL DEFAULT 'text',
    choices text NOT NULL DEFAULT '[]',
    position integer NOT NULL DEFAULT 0,
    created_by text NOT NULL,
    created_at timestamp NOT NULL,
    retired_by text,
    retired_at timestamp,
    CONSTRAINT psm_custom_fields_pkey PRIMARY KEY (id)
);

CREATE TABLE psm_custom_values (
    id serial NOT NULL,
    field_id integer NOT NULL,
    target_key text NOT NULL,
    value text NOT NULL DEFAULT '',
    by text NOT NULL,
    at timestamp NOT NULL,
    CONSTRAINT psm_custom_values_pkey PRIMARY KEY (id),
    CONSTRAINT psm_custom_values_field_id_fkey FOREIGN KEY (field_id) REFERENCES psm_custom_fields (id)
);
CREATE INDEX ix_psm_custom_values_field_id ON psm_custom_values (field_id);

-- Lot 12 (11/12/2026): the recertification of the catalogue by the Service Owners
CREATE TABLE psm_recertifications (
    id serial NOT NULL,
    name text NOT NULL,
    services text NOT NULL DEFAULT '[]',
    due_on date,
    opened_by text NOT NULL,
    opened_at timestamp NOT NULL,
    closed_by text,
    closed_at timestamp,
    CONSTRAINT psm_recertifications_pkey PRIMARY KEY (id)
);

CREATE TABLE psm_recert_answers (
    id serial NOT NULL,
    campaign_id integer NOT NULL,
    code text NOT NULL,
    answer text NOT NULL,
    note text NOT NULL DEFAULT '',
    by text NOT NULL,
    at timestamp NOT NULL,
    CONSTRAINT psm_recert_answers_pkey PRIMARY KEY (id),
    CONSTRAINT psm_recert_answers_campaign_id_fkey FOREIGN KEY (campaign_id) REFERENCES psm_recertifications (id)
);
CREATE INDEX ix_psm_recert_answers_campaign_id ON psm_recert_answers (campaign_id);
