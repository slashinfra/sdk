//! The HTTP client: the API, an SVM's own API, and the values that tab completion offers.

use crate::auth::JsonBody;
use crate::{
    Result,
    config::{Config, read_config},
    environment::{Environment, environment},
    timing::{self, Client, Response},
    usage_with_fix,
};
use clap_complete::engine::CompletionCandidate;
use reqwest::Method;
use serde_json::{Value, json};
use std::{cell::RefCell, collections::BTreeSet, time::Duration};

#[derive(Clone)]
struct Target {
    base: String,
    resource: Option<String>,
}

#[derive(Clone)]
pub(super) struct Connection {
    pub(super) client: Client,
    pub(super) base: String,
    api_base: String,
    /// The SVM host resource whose access token a request uses, or None for the API.
    pub(super) svm_resource: Option<String>,
    target: RefCell<Option<Target>>,
    pub(super) default_svm: String,
    pub(super) project: Option<String>,
    pub(super) svm: String,
    /// The SVM that the command named, or None when it fell back to the default: the hint of `toolset_missing` prints it.
    pub(super) named_svm: Option<String>,
}

/// The API origin of the process: `SI_API_URL`, then the saved `api_url`, then production.
pub(super) fn api_base_from(config: &Config, environment: &Environment) -> String {
    environment
        .si_api_url
        .clone()
        .unwrap_or_else(|| {
            if config.api_url.is_empty() {
                "https://api.slashinfra.com".into()
            } else {
                config.api_url.clone()
            }
        })
        .trim_end_matches('/')
        .to_owned()
}

pub(super) fn api_base() -> Result<String> {
    let config = read_config()?;
    let environment = environment()?;
    Ok(api_base_from(&config, environment))
}

fn check_svm_reference(reference: &str) -> Result<()> {
    let json_like = reference.starts_with(['{', '[']);
    if !json_like && !reference.chars().any(char::is_whitespace) {
        return Ok(());
    }
    let (fix, next) = if json_like {
        (
            "This is JSON, not an SVM name; pass the name field.",
            "si svm create … --json | jq -r .name",
        )
    } else {
        (
            "An SVM name has no spaces; pass the name, id or address.",
            "si svm ls",
        )
    };
    Err(crate::refusal(
        "invalid_svm_reference",
        "This is not an SVM name, id or address.",
        fix,
        Some(next.to_owned()),
    ))
}

impl Connection {
    pub(super) fn api(project: Option<&str>) -> Result<Self> {
        let config = read_config()?;
        let environment = environment()?;
        let client = Client::build(
            reqwest::blocking::Client::builder()
                .timeout(Duration::from_secs(35))
                .redirect(reqwest::redirect::Policy::none())
                .user_agent(user_agent()),
            true,
        )?;
        let base = api_base_from(&config, environment);
        Ok(Self {
            client,
            base: base.clone(),
            api_base: base,
            svm_resource: None,
            target: RefCell::new(None),
            default_svm: config.default_svm,
            project: project.map(String::from),
            svm: String::new(),
            named_svm: None,
        })
    }

    pub(super) fn svm(svm: Option<&str>, project: Option<&str>) -> Result<Self> {
        Ok(Self::svm_target(svm, project)?.0)
    }

    /// The API connection with the base of the resolved SVM host, and the SVM id.
    pub(super) fn svm_target(svm: Option<&str>, project: Option<&str>) -> Result<(Self, String)> {
        let started = timing::started();
        let mut control = false;
        let result = (|| -> Result<(Self, String)> {
            let mut connection = Self::api(project)?;
            let reference = if svm.is_none() && connection.default_svm.is_empty() {
                control = true;
                connection.reference(svm)?
            } else {
                connection.reference(svm)?
            };
            let (id, origin, looked_up) = match connection.resolve_record(&reference)? {
                Resolved::Known {
                    id,
                    origin,
                    looked_up,
                    ..
                } => (id, origin, looked_up),
                Resolved::Reference { reference, origin } => (reference, Some(origin), false),
            };
            control |= looked_up;
            connection.named_svm = svm.map(String::from);
            connection.svm = reference;
            let test_origin = test_origin()?;
            let svm_origin = match origin {
                Some(origin) => origin,
                None if test_origin.is_some() => format!("https://{id}.slashinfra.dev"),
                None => {
                    control = true;
                    connection.svm_base_from_api(&id)?
                }
            };
            connection.svm_resource = Some(svm_origin.clone());
            connection.base = test_origin.unwrap_or(svm_origin);
            Ok((connection, id))
        })();
        if let Some(started) = started {
            timing::emit(
                "resolve",
                None,
                started,
                json!({ "source": if control { "control" } else { "local" } }),
            );
        }
        result
    }

    /// The SVM reference the user named, the saved default, or the only SVM of the project.
    pub(super) fn reference(&self, svm: Option<&str>) -> Result<String> {
        if let Some(svm) = svm {
            check_svm_reference(svm)?;
            crate::set_svm_reference(svm);
            return Ok(svm.into());
        }
        if !self.default_svm.is_empty() {
            check_svm_reference(&self.default_svm)?;
            crate::set_svm_reference(&self.default_svm);
            return Ok(self.default_svm.clone());
        }
        let rows = svm_rows(self, &[])?;
        let reference = match rows.as_slice() {
            [] => {
                return Err(usage_with_fix(
                    "no SVM yet; run si svm create",
                    "run si svm create",
                ));
            }
            [row] => svm_id(row)?,
            _ => {
                return Err(usage_with_fix(
                    "several SVMs; name one or run si svm default",
                    "run si svm default <svm>",
                ));
            }
        };
        crate::set_svm_reference(&reference);
        Ok(reference)
    }

    /// An API path with the project of the command as its `project` query, when one is set.
    pub(super) fn scoped(&self, path: &str) -> String {
        match &self.project {
            Some(project) => format!(
                "{path}{}project={}",
                if path.contains('?') { '&' } else { '?' },
                encode(project)
            ),
            None => path.into(),
        }
    }

    /// The SVM reference of an inbox or detail command: the named SVM, the saved default, or this SVM inside one.
    pub(super) fn target_reference(&self, svm: Option<&str>) -> Result<String> {
        if let Some(svm) = svm {
            check_svm_reference(svm)?;
            crate::set_svm_reference(svm);
            return Ok(svm.into());
        }
        if !self.default_svm.is_empty() {
            check_svm_reference(&self.default_svm)?;
            crate::set_svm_reference(&self.default_svm);
            return Ok(self.default_svm.clone());
        }
        if self.inside_svm()? {
            crate::set_svm_reference("self");
            return Ok("self".into());
        }
        self.reference(None)
    }

    /// Whether the credential of this process is an SVM's workload identity.
    pub(super) fn inside_svm(&self) -> Result<bool> {
        crate::oauth::inside_svm(&self.api_base)
    }

    /// An SVM API path; `self` has no `project` query.
    pub(super) fn svm_endpoint(&self, reference: &str, suffix: &str) -> String {
        if reference == "self" {
            format!("/svms/self{suffix}")
        } else {
            self.scoped(&format!("/svms/{}{suffix}", encode(reference)))
        }
    }

    pub(super) fn resolve(&self, svm: &str) -> Result<ResolvedSvm> {
        check_svm_reference(svm)?;
        crate::set_svm_reference(svm);
        let started = timing::started();
        let result = self.resolve_id(svm);
        let (resolved, looked_up) = match result {
            Ok(resolved) => resolved,
            Err(error) => {
                if let Some(started) = started {
                    timing::emit("resolve", None, started, json!({ "source": "control" }));
                }
                return Err(error);
            }
        };
        if let Some(started) = started {
            timing::emit(
                "resolve",
                None,
                started,
                json!({ "source": if looked_up { "control" } else { "local" } }),
            );
        }
        Ok(resolved)
    }

    fn resolve_id(&self, svm: &str) -> Result<(ResolvedSvm, bool)> {
        match self.resolve_record(svm)? {
            Resolved::Known {
                id,
                looked_up,
                label,
                ..
            } => Ok((ResolvedSvm { id, label }, looked_up)),
            Resolved::Reference { reference, .. } => {
                let (id, _, label) = self.fetch_resolution(&reference)?;
                Ok((
                    ResolvedSvm {
                        id,
                        label: Some(label),
                    },
                    true,
                ))
            }
        }
    }

    /// The id of the SVM, its origin when a saved template or the `url` field of the record names one, and whether a control record
    /// was fetched; a bare id needs no lookup.
    fn resolve_record(&self, svm: &str) -> Result<Resolved> {
        if is_svm_id(svm) {
            return Ok(Resolved::Known {
                id: svm.into(),
                origin: self.template_origin(svm)?,
                looked_up: false,
                label: None,
            });
        }
        if svm.contains('.') {
            // `%h` of an SSH ProxyCommand is the SVM's host: a host that matches the saved template resolves without a lookup,
            // and a host whose template value is a name resolves that name in the command's project.
            if let Some((host, value)) = self.typed_host_match(svm)? {
                if is_svm_id(&value) {
                    return Ok(Resolved::Known {
                        id: value,
                        origin: Some(format!("https://{host}")),
                        looked_up: false,
                        label: None,
                    });
                }
                if is_svm_label(&value) {
                    return Ok(Resolved::Reference {
                        reference: svm.into(),
                        origin: format!("https://{host}"),
                    });
                }
                return self.resolve_name(&value);
            }
            let (id, origin, label) = self.fetch_resolution(svm)?;
            return Ok(Resolved::Known {
                id,
                origin,
                looked_up: true,
                label: Some(label),
            });
        }
        if is_svm_label(svm)
            && let Some(origin) = self.template_origin(svm)?
        {
            return Ok(Resolved::Reference {
                reference: svm.into(),
                origin,
            });
        }
        self.resolve_name(svm)
    }

    fn resolve_name(&self, svm: &str) -> Result<Resolved> {
        let credential = crate::oauth::credential_for(&self.api_base)?;
        if let Some(credential) = credential.as_deref()
            && let Some(cached) =
                crate::state::svm_name(&self.api_base, credential, self.project.as_deref(), svm)?
        {
            let origin = match cached.host {
                Some(host) => Some(format!("https://{host}")),
                None => self.template_origin(&cached.id)?,
            };
            return Ok(Resolved::Known {
                id: cached.id,
                origin,
                looked_up: false,
                label: Some(svm.to_owned()),
            });
        }
        let (id, origin, label) = self.fetch_resolution(svm)?;
        Ok(Resolved::Known {
            id,
            origin,
            looked_up: true,
            label: Some(label),
        })
    }

    fn fetch_resolution(&self, reference: &str) -> Result<(String, Option<String>, String)> {
        let body = self.record(reference)?;
        let id = body
            .get("id")
            .and_then(Value::as_str)
            .map(String::from)
            .ok_or_else(|| {
                format!("the API did not name the id of SVM \"{reference}\"; run si svm ls")
            })?;
        let origin = record_origin(&body)?;
        self.remember_record(&body)?;
        let host = record_host(&body);
        let label = if host.is_none() && is_svm_label(reference) {
            reference.to_owned()
        } else {
            svm_label(&body)
        };
        let credential = crate::oauth::credential_for(&self.api_base)?;
        if let Some(credential) = credential.as_deref() {
            crate::state::save_svm_name(
                &self.api_base,
                credential,
                self.project.as_deref(),
                reference,
                &id,
                host.as_deref(),
            )?;
        }
        Ok((id, origin, label))
    }

    fn template_origin(&self, label: &str) -> Result<Option<String>> {
        Ok(self
            .saved_host_template()?
            .map(|template| format!("https://{}", template.replace("{id}", label))))
    }

    /// The part of an SVM's host after its name: `.slashinfra.dev` in production, `-dev.slashinfra.dev` on dev. It comes from the host
    /// template saved when the login first resolved an SVM; before that it is the production zone.
    pub(super) fn host_suffix(&self) -> Result<String> {
        self.saved_host_template()?;
        Ok(crate::current_host_suffix())
    }

    fn saved_host_template(&self) -> Result<Option<String>> {
        let credential = crate::oauth::credential_for(&self.api_base)?;
        let template = match credential.as_deref() {
            Some(credential) => crate::state::host_template(&self.api_base, credential)?,
            None => None,
        };
        if let Some(template) = &template
            && let Some((_, suffix)) = template.split_once("{id}")
        {
            crate::set_host_suffix(suffix);
        }
        Ok(template)
    }

    fn typed_host_match(&self, host: &str) -> Result<Option<(String, String)>> {
        let Some(template) = self.saved_host_template()? else {
            return Ok(None);
        };
        if host.contains(['/', '@', ':']) || host.chars().any(char::is_whitespace) {
            return Ok(None);
        }
        let host = host.to_ascii_lowercase();
        let template = template.to_ascii_lowercase();
        let Some((prefix, suffix)) = template.split_once("{id}") else {
            return Ok(None);
        };
        let Some(value) = host
            .strip_prefix(prefix)
            .and_then(|rest| rest.strip_suffix(suffix))
        else {
            return Ok(None);
        };
        if !(is_svm_id(value) || is_svm_label(value) || is_svm_name(value)) {
            return Ok(None);
        }
        let value = value.to_owned();
        Ok(Some((host, value)))
    }

    pub(super) fn record(&self, svm: &str) -> Result<Value> {
        let response = crate::auth::request(
            &self.client,
            &Method::GET,
            &self.api_base,
            None,
            &self.scoped(&format!("/svms/{}", encode(svm))),
            None,
        )?;
        crate::auth::checked(response, "run si svm ls")?.body_json()
    }

    /// The id and the host of an SVM as the API names them in its `url`: the host of a preview port is `<port>-<host>`.
    pub(super) fn svm_host(&self, svm: &str) -> Result<(String, String)> {
        let started = timing::started();
        let mut control = false;
        let result = (|| -> Result<(String, String)> {
            let (id, origin, looked_up) = match self.resolve_record(svm)? {
                Resolved::Known {
                    id,
                    origin,
                    looked_up,
                    ..
                } => (id, origin, looked_up),
                Resolved::Reference { reference, origin } => {
                    let body = self.record(&reference)?;
                    let id = body
                        .get("id")
                        .and_then(Value::as_str)
                        .map(String::from)
                        .ok_or_else(|| {
                            format!(
                                "the API did not name the id of SVM \"{reference}\"; run si svm ls"
                            )
                        })?;
                    self.remember_record(&body)?;
                    (id, Some(origin), true)
                }
            };
            control |= looked_up;
            let base = if let Some(origin) = origin {
                origin
            } else {
                control = true;
                self.svm_base_from_api(&id)?
            };
            let host = url::Url::parse(&base)?
                .host_str()
                .ok_or("the API did not name the host of the SVM; run si svm ls")?
                .to_owned();
            Ok((id, host))
        })();
        if let Some(started) = started {
            timing::emit(
                "resolve",
                None,
                started,
                json!({ "source": if control { "control" } else { "local" } }),
            );
        }
        result
    }

    /// The base of `https://<host>/bin/bash` of the API record of a bare id.
    fn svm_base_from_api(&self, id: &str) -> Result<String> {
        let body = self.record(id)?;
        let base = record_origin(&body)?
            .ok_or_else(|| format!("the API did not name the URL of SVM {id}; run si svm ls"))?;
        self.remember_record(&body)?;
        Ok(base)
    }

    /// Saves the host template and the name of an SVM record that names them.
    pub(super) fn remember_record(&self, record: &Value) -> Result<()> {
        self.remember_records(std::slice::from_ref(record))
    }

    fn remember_records(&self, records: &[Value]) -> Result<()> {
        let templates = records
            .iter()
            .filter_map(host_template)
            .collect::<BTreeSet<_>>();
        let credential = crate::oauth::credential_for(&self.api_base)?;
        let Some(credential) = credential.as_deref() else {
            return Ok(());
        };
        for template in templates {
            crate::state::save_host_template(&self.api_base, credential, &template)?;
        }
        for record in records {
            let Some(name) = record
                .get("name")
                .and_then(Value::as_str)
                .filter(|name| !name.is_empty())
            else {
                continue;
            };
            let Some(id) = record
                .get("id")
                .and_then(Value::as_str)
                .filter(|id| !id.is_empty())
            else {
                continue;
            };
            let host = record_host(record);
            crate::state::save_svm_name(
                &self.api_base,
                credential,
                self.project.as_deref(),
                name,
                id,
                host.as_deref(),
            )?;
        }
        Ok(())
    }

    pub(super) fn forget_svm_names(&self, id: &str) -> Result<()> {
        let credential = crate::oauth::credential_for(&self.api_base)?;
        if let Some(credential) = credential.as_deref() {
            crate::state::clear_svm_names_for_id(&self.api_base, credential, id)?;
        }
        Ok(())
    }

    pub(super) fn send(&self, method: Method, path: &str, body: Vec<u8>) -> Result<Response> {
        self.dispatch(method, path, body, false)
    }

    /// A file request of the SVM host: `Accept: application/json` makes a refusal the `{error, code}` body that
    /// [`crate::auth::checked`] reads; without it the host answers plain text and the error would read as internal. A command request must not
    /// send it, because it asks `/bin/bash` for the JSON result format.
    pub(super) fn send_file(&self, method: Method, path: &str, body: Vec<u8>) -> Result<Response> {
        self.dispatch(method, path, body, true)
    }

    #[allow(clippy::needless_pass_by_value)]
    fn dispatch(
        &self,
        method: Method,
        path: &str,
        body: Vec<u8>,
        accept_json: bool,
    ) -> Result<Response> {
        let target = self.request_target();
        let retryable = self.is_named_target();
        let response = self.send_request(&target, &method, path, &body, accept_json)?;
        if self.svm.is_empty() || !is_svm_not_found(&response) {
            return Ok(response);
        }
        if !retryable {
            return Err(crate::auth::svm_not_found());
        }
        let credential = crate::oauth::credential_for(&self.api_base)?;
        if let Some(credential) = credential.as_deref() {
            crate::state::clear_svm_name(
                &self.api_base,
                credential,
                self.project.as_deref(),
                &self.svm,
            )?;
        }
        let fresh = self.fresh_target_for_name()?;
        self.target.replace(Some(fresh.clone()));
        let response = self.send_request(&fresh, &method, path, &body, accept_json)?;
        if is_svm_not_found(&response) {
            return Err(crate::auth::svm_not_found());
        }
        Ok(response)
    }

    fn request_target(&self) -> Target {
        self.target.borrow().clone().unwrap_or_else(|| Target {
            base: self.base.clone(),
            resource: self.svm_resource.clone(),
        })
    }

    pub(super) fn request_base(&self) -> String {
        self.request_target().base
    }

    pub(super) fn request_resource(&self) -> Option<String> {
        self.request_target().resource
    }

    fn is_named_target(&self) -> bool {
        if self.svm.is_empty() {
            return false;
        }
        let reference = svm_id_of_host(&self.svm).unwrap_or(&self.svm);
        !is_svm_id(reference) && !reference.contains('.')
    }

    fn fresh_target_for_name(&self) -> Result<Target> {
        let (id, origin, _) = self.fetch_resolution(&self.svm)?;
        let test_origin = test_origin()?;
        let svm_origin = match origin {
            Some(origin) => origin,
            None if test_origin.is_some() => format!("https://{id}.slashinfra.dev"),
            None => self.svm_base_from_api(&id)?,
        };
        Ok(Target {
            base: test_origin.unwrap_or_else(|| svm_origin.clone()),
            resource: Some(svm_origin),
        })
    }

    fn send_request(
        &self,
        target: &Target,
        method: &Method,
        path: &str,
        body: &[u8],
        accept_json: bool,
    ) -> Result<Response> {
        let url = format!("{}{path}", target.base);
        let mut refreshed = false;
        let mut attempt = 1;
        loop {
            let headers = crate::oauth::auth_headers(&self.client, target.resource.as_deref())?;
            let request = headers
                .apply(self.client.request(method.clone(), &url))
                .header("content-type", "application/octet-stream")
                .body(body.to_vec());
            let response = if accept_json {
                request.header("accept", "application/json")
            } else {
                request
            }
            .send()?;
            if !refreshed
                && crate::oauth::is_invalid_token(response.status(), response.headers())
                && headers.invalidate()?
            {
                refreshed = true;
                continue;
            }
            let response = crate::auth::check_login_response(&headers, response)?;
            if attempt >= crate::auth::RETRY_ATTEMPTS
                || !crate::auth::retryable_status(method, response.status())
            {
                return Ok(response);
            }
            let delay = crate::auth::retry_delay(response.headers(), attempt);
            drop(response);
            std::thread::sleep(delay);
            attempt += 1;
        }
    }

    pub(super) fn checked(&self, method: Method, path: &str, body: Vec<u8>) -> Result<Response> {
        self.checked_response(self.send(method, path, body)?, "run si svm ls")
    }

    /// [`Connection::send_file`] with the status check.
    pub(super) fn checked_file(
        &self,
        method: Method,
        path: &str,
        body: Vec<u8>,
    ) -> Result<Response> {
        self.checked_response(self.send_file(method, path, body)?, "run si svm ls")
    }

    /// A response of the SVM host: the gate's `svm_not_found` names the SVM that the connection resolved; every other 404 is the path's.
    pub(super) fn checked_response(&self, response: Response, hint: &str) -> Result<Response> {
        if !self.svm.is_empty() && is_svm_not_found(&response) {
            return Err(crate::auth::svm_not_found());
        }
        crate::auth::checked(response, hint)
            .map_err(|error| crate::auth::naming_svm(error, self.named_svm.as_deref()))
    }

    /// An API request with a JSON body and the matching content type, without the status check.
    #[allow(clippy::needless_pass_by_value)]
    pub(super) fn send_json(&self, method: Method, path: &str, body: &Value) -> Result<Response> {
        let url = format!("{}{path}", self.base);
        let mut refreshed = false;
        loop {
            let headers = crate::oauth::auth_headers(&self.client, self.svm_resource.as_deref())?;
            let response = headers
                .apply(self.client.request(method.clone(), &url))
                .json(body)
                .send()?;
            if !refreshed
                && crate::oauth::is_invalid_token(response.status(), response.headers())
                && headers.invalidate()?
            {
                refreshed = true;
                continue;
            }
            return crate::auth::check_login_response(&headers, response);
        }
    }

    /// An API request with a JSON body and the matching content type.
    pub(super) fn checked_json(
        &self,
        method: Method,
        path: &str,
        body: &Value,
    ) -> Result<Response> {
        self.checked_response(self.send_json(method, path, body)?, "run si svm ls")
    }
}

/// Whether the answer is the gate's `svm_not_found`: the one 404 of a machine host that names the SVM, not the path in it.
fn is_svm_not_found(response: &Response) -> bool {
    response.status() == reqwest::StatusCode::NOT_FOUND
        && response
            .headers()
            .get("x-si-error")
            .and_then(|value| value.to_str().ok())
            == Some("svm_not_found")
}

/// The identity every API and machine request carries: `si/<version> (<os>-<arch>)`.
pub(super) fn user_agent() -> String {
    let os = match std::env::consts::OS {
        "macos" => "darwin",
        os => os,
    };
    let arch = match std::env::consts::ARCH {
        "aarch64" => "arm64",
        "x86_64" => "x64",
        arch => arch,
    };
    format!("si/{} ({os}-{arch})", env!("CARGO_PKG_VERSION"))
}

pub(super) fn encode(value: &str) -> String {
    url::form_urlencoded::byte_serialize(value.as_bytes())
        .collect::<String>()
        .replace('+', "%20")
}

pub(super) fn query(
    words: &[String],
    cwd: Option<&str>,
    timeout: Option<u64>,
    env: &[String],
) -> String {
    query_with_user(words, cwd, timeout, env, None)
}

pub(super) fn query_with_user(
    words: &[String],
    cwd: Option<&str>,
    timeout: Option<u64>,
    env: &[String],
    user: Option<&str>,
) -> String {
    let mut query = url::form_urlencoded::Serializer::new(String::new());
    for word in words {
        query.append_pair("arg", word);
    }
    if let Some(cwd) = cwd {
        query.append_pair("cwd", cwd);
    }
    if let Some(user) = user {
        query.append_pair("user", user);
    }
    if let Some(timeout) = timeout {
        query.append_pair("timeout", &timeout.to_string());
    }
    for variable in env {
        query.append_pair("env", variable);
    }
    query.finish()
}

pub(super) fn exit_code(response: &Response, required: bool) -> Result<u8> {
    match response.headers().get("x-exit-code") {
        Some(value) => Ok(value
            .to_str()?
            .parse::<u8>()
            .map_err(|_| "the SVM reported an invalid exit code")?),
        None if required => Err("the SVM did not report an exit code; retry the command".into()),
        None => Ok(0),
    }
}

/// One `--label KEY=VALUE` pair; the first `=` splits it, so a value may hold more.
pub(super) fn label_pair<'a>(label: &'a str, hint: &str) -> Result<(&'a str, &'a str)> {
    let (key, value) = label.split_once('=').ok_or_else(|| {
        usage_with_fix(
            format!("--label takes KEY=VALUE; run {hint}"),
            "write --label as KEY=VALUE, such as --label app=web.",
        )
    })?;
    if key.is_empty() {
        return Err(usage_with_fix(
            "--label needs a non-empty KEY in KEY=VALUE",
            "write --label as KEY=VALUE, such as --label app=web.",
        ));
    }
    Ok((key, value))
}

/// Every SVM of the pages that the API returns, with the `label.<key>=<value>` pairs of `si svm ls`.
pub(super) fn svm_rows(connection: &Connection, labels: &[String]) -> Result<Vec<Value>> {
    let mut rows = Vec::new();
    let mut cursor: Option<String> = None;
    loop {
        let mut query = url::form_urlencoded::Serializer::new(String::new());
        if let Some(project) = &connection.project {
            query.append_pair("project", project);
        }
        for label in labels {
            let (key, value) = label_pair(label, "si svm ls --help")?;
            query.append_pair(&format!("label.{key}"), value);
        }
        if let Some(cursor) = &cursor {
            query.append_pair("cursor", cursor);
        }
        let page: Value = crate::auth::checked(
            connection.send(Method::GET, &format!("/svms?{}", query.finish()), vec![])?,
            "run si login",
        )?
        .body_json()?;
        let page_rows = page
            .get("svms")
            .and_then(Value::as_array)
            .ok_or("the API did not return an SVM list")?;
        connection.remember_records(page_rows)?;
        rows.extend(page_rows.iter().cloned());
        match page.get("next_cursor").and_then(Value::as_str) {
            Some(next) => cursor = Some(next.into()),
            None => return Ok(rows),
        }
    }
}

pub(super) fn svm_id(row: &Value) -> Result<String> {
    row.get("id")
        .and_then(Value::as_str)
        .map(String::from)
        .ok_or_else(|| "the API did not name the id of an SVM; run si svm ls".into())
}

pub(super) struct ResolvedSvm {
    pub(super) id: String,
    pub(super) label: Option<String>,
}

enum Resolved {
    Known {
        id: String,
        origin: Option<String>,
        looked_up: bool,
        label: Option<String>,
    },
    Reference {
        reference: String,
        origin: String,
    },
}

/// The id at the start of a host form `<id>[-suffix].<domain>`, or None when `svm` is not such a host.
fn svm_id_of_host(svm: &str) -> Option<&str> {
    let (label, _) = svm.split_once('.')?;
    let id = label.get(..10)?;
    let rest = label.get(10..)?;
    (is_svm_id(id) && (rest.is_empty() || rest.starts_with('-'))).then_some(id)
}

pub(super) fn is_svm_id(value: &str) -> bool {
    value.len() == 10
        && value
            .bytes()
            .all(|character| b"0123456789abcdefghjkmnpqrstvwxyz".contains(&character))
}

fn is_svm_label(value: &str) -> bool {
    let Some((name, tail)) = value.rsplit_once('-') else {
        return false;
    };
    let mut characters = name.bytes();
    let Some(first) = characters.next() else {
        return false;
    };
    first.is_ascii_lowercase()
        && name.len() <= 32
        && characters.all(|byte| byte.is_ascii_lowercase() || byte.is_ascii_digit() || byte == b'-')
        && tail.len() == 4
        && tail
            .bytes()
            .all(|byte| b"0123456789abcdefghjkmnpqrstvwxyz".contains(&byte))
        && tail.bytes().any(|byte| byte.is_ascii_digit())
}

fn is_svm_name(value: &str) -> bool {
    let mut characters = value.bytes();
    let Some(first) = characters.next() else {
        return false;
    };
    first.is_ascii_lowercase()
        && value.len() <= 32
        && characters.all(|byte| byte.is_ascii_lowercase() || byte.is_ascii_digit() || byte == b'-')
        && !is_svm_id(value)
}

fn address_label_of_first(first: &str) -> Option<&str> {
    if is_svm_label(first) {
        return Some(first);
    }
    let label = first.strip_suffix("-dev")?;
    is_svm_label(label).then_some(label)
}

pub(super) fn svm_label(record: &Value) -> String {
    if let Some(name) = record
        .get("name")
        .and_then(Value::as_str)
        .filter(|name| !name.is_empty())
    {
        return name.to_owned();
    }
    let id = record.get("id").and_then(Value::as_str).unwrap_or("");
    record_host(record)
        .and_then(|host| label_of_host(&host, id))
        .unwrap_or_else(|| id.to_owned())
}

pub(super) fn address_label(record: &Value) -> String {
    let id = record.get("id").and_then(Value::as_str).unwrap_or("");
    record_host(record)
        .and_then(|host| label_of_host(&host, id))
        .unwrap_or_default()
}

fn label_of_host(host: &str, id: &str) -> Option<String> {
    let first = host.split('.').next()?;
    if !id.is_empty()
        && (first == id
            || first
                .strip_prefix(id)
                .is_some_and(|rest| rest.starts_with('-')))
    {
        return Some(id.to_owned());
    }
    address_label_of_first(first).map(str::to_owned)
}

fn record_host(record: &Value) -> Option<String> {
    if let Some(host) = record
        .get("host")
        .and_then(Value::as_str)
        .filter(|host| !host.is_empty())
    {
        return Some(host.to_owned());
    }
    record
        .get("url")
        .and_then(Value::as_str)
        .and_then(|url| url::Url::parse(url).ok())
        .and_then(|url| url.host_str().map(str::to_owned))
}

fn record_origin(record: &Value) -> Result<Option<String>> {
    if let Some(host) = record
        .get("host")
        .and_then(Value::as_str)
        .filter(|host| !host.is_empty())
    {
        return Ok(Some(format!("https://{host}")));
    }
    record
        .get("url")
        .and_then(Value::as_str)
        .map(svm_base)
        .transpose()
}

/// The host of a record's `host` or `url` with its leading label or id replaced by `{id}`.
fn host_template(record: &Value) -> Option<String> {
    let id = record
        .get("id")
        .and_then(Value::as_str)
        .filter(|id| !id.is_empty())?;
    let host = record_host(record)?;
    if !host.contains('.') {
        return None;
    }
    let prefix = if let Some(rest) = host.strip_prefix(id)
        && (rest.starts_with('.') || rest.starts_with('-'))
    {
        id.len()
    } else {
        let first = host.split('.').next()?;
        address_label_of_first(first)?.len()
    };
    Some(format!("{{id}}{}", host.get(prefix..)?))
}

/// The origin of the SVM API in a test: `SI_TEST_SVM_ORIGIN` points the client at a local server, and only a debug build reads it.
fn test_origin() -> Result<Option<String>> {
    if cfg!(debug_assertions) {
        Ok(environment()?.si_test_svm_origin.clone())
    } else {
        Ok(None)
    }
}

/// `https://<host>/bin/bash` as the base of every machine request: its scheme, host and port.
fn svm_base(url: &str) -> Result<String> {
    let url = url::Url::parse(url)?;
    let host = url
        .host_str()
        .ok_or("the API did not name the host of the SVM; run si svm ls")?;
    let port = url
        .port()
        .map_or_else(String::new, |port| format!(":{port}"));
    Ok(format!("{}://{host}{port}", url.scheme()))
}

const COMPLETION_TIMEOUT: Duration = Duration::from_secs(2);

/// The SVMs of `si svm ls` as shell completion values: the id of each row, and its name when unique.
pub(super) fn svm_candidates() -> Vec<CompletionCandidate> {
    completion_values(|| {
        let connection = Connection::api(None)?;
        let rows = svm_rows(&connection, &[])?;
        svm_completion_candidates(&rows)
    })
    .unwrap_or_default()
}

/// The projects of `si org project ls` as shell completion values.
pub(super) fn project_candidates() -> Vec<CompletionCandidate> {
    list_candidates("/projects", "name")
}

/// The `key` of every row that `GET <path>` lists in the default project, as shell completion values.
///
/// ```text
/// list_candidates("/profiles", "name") // ["ci", "web"]
/// ```
pub(super) fn list_candidates(path: &'static str, key: &'static str) -> Vec<CompletionCandidate> {
    completion_values(move || {
        let connection = Connection::api(None)?;
        let rows: Value =
            crate::auth::checked(connection.send(Method::GET, path, vec![])?, "run si login")?
                .body_json()?;
        Ok(rows
            .as_array()
            .ok_or("the API did not return a list")?
            .iter()
            .filter_map(|row| row.get(key).and_then(Value::as_str))
            .map(CompletionCandidate::new)
            .collect::<Vec<_>>())
    })
    .unwrap_or_default()
}

/// Fixed words as shell completion values, such as `auto` and `off` of a sleep mode.
pub(super) fn fixed_candidates(values: &[&str]) -> Vec<CompletionCandidate> {
    values
        .iter()
        .copied()
        .map(CompletionCandidate::new)
        .collect()
}

/// `--toolsets` after its last comma: the catalog names of `GET /toolsets`, `all` and `none`, each after the words already typed.
pub(super) fn toolset_candidates(current: &std::ffi::OsStr) -> Vec<CompletionCandidate> {
    let word = current.to_string_lossy().into_owned();
    let (typed, last) = word
        .rfind(',')
        .and_then(|comma| Some((word.get(..=comma)?, word.get(comma + 1..)?)))
        .unwrap_or(("", word.as_str()));
    let names = completion_values(|| {
        let connection = Connection::api(None)?;
        let catalog: Value = crate::auth::checked(
            connection.send(Method::GET, "/toolsets", vec![])?,
            "run si login",
        )?
        .body_json()?;
        Ok(catalog
            .get("items")
            .and_then(Value::as_array)
            .ok_or("the API did not return a toolset catalog")?
            .iter()
            .filter_map(|item| item.get("name").and_then(Value::as_str))
            .chain(["all", "none"])
            .map(String::from)
            .collect::<Vec<_>>())
    })
    .unwrap_or_default();
    names
        .iter()
        .filter(|name| name.starts_with(last))
        .map(|name| CompletionCandidate::new(format!("{typed}{name}")))
        .collect()
}

fn svm_completion_candidates(rows: &[Value]) -> Result<Vec<CompletionCandidate>> {
    let names = rows
        .iter()
        .filter_map(|row| row.get("name").and_then(Value::as_str))
        .filter(|name| !name.is_empty())
        .collect::<Vec<_>>();
    rows.iter()
        .map(|row| {
            let id = svm_id(row)?;
            let name = row
                .get("name")
                .and_then(Value::as_str)
                .filter(|name| !name.is_empty());
            let mut candidates = vec![match name {
                Some(name) => CompletionCandidate::new(id).help(Some(name.to_owned().into())),
                None => CompletionCandidate::new(id),
            }];
            if let Some(name) = name
                && names.iter().filter(|other| **other == name).count() == 1
            {
                candidates.push(CompletionCandidate::new(name));
            }
            Ok(candidates)
        })
        .collect::<Result<Vec<_>>>()
        .map(|candidates| candidates.into_iter().flatten().collect())
}

/// Runs a completion lookup on another thread with a total deadline, so a slow or down API prints nothing.
pub(super) fn completion_values<T: Send + 'static>(
    load: impl FnOnce() -> Result<T> + Send + 'static,
) -> Option<T> {
    let (sender, receiver) = std::sync::mpsc::channel();
    std::thread::spawn(move || {
        if sender.send(load().ok()).is_err() {
            // The deadline answered first; the caller keeps its empty candidate list.
        }
    });
    match receiver.recv_timeout(COMPLETION_TIMEOUT) {
        Ok(Some(value)) => Some(value),
        Ok(None) | Err(_) => None,
    }
}

#[cfg(test)]
mod tests {
    use super::{host_template, is_svm_label, label_of_host};

    #[test]
    fn address_labels_are_a_name_and_a_tail() {
        for label in ["web-k4m2", "my-app-2-x9z1", "quiet-otter-k4m2"] {
            assert!(is_svm_label(label), "{label}");
        }
        for label in ["web", "web-kkkk", "Web-k4m2"] {
            assert!(!is_svm_label(label), "{label}");
        }
    }

    #[test]
    fn an_address_host_yields_its_label_and_template() {
        let id = "k4m2p9q4ra";
        assert_eq!(
            label_of_host("web-k4m2-dev.slashinfra.dev", id).as_deref(),
            Some("web-k4m2")
        );
        let record = serde_json::json!({
            "id": id,
            "host": "web-k4m2-dev.slashinfra.dev",
        });
        assert_eq!(
            host_template(&record).as_deref(),
            Some("{id}-dev.slashinfra.dev")
        );
    }
}
