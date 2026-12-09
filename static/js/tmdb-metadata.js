(() => {
  const root = document.getElementById('tmdb-metadata-workflow');
  if (!root) return;

  const byId = (id) => document.getElementById(id);
  const typeField = byId('tmdb-type');
  const queryField = byId('tmdb-query');
  const yearField = byId('tmdb-year');
  const searchButton = byId('tmdb-search');
  const enrichButton = byId('tmdb-enrich');
  const status = byId('tmdb-status');
  const resultsNode = byId('tmdb-results');
  const selectedNode = byId('tmdb-selected');
  const enrichmentNode = byId('tmdb-ai-fields');
  const metadataInput = byId('tmdb-metadata');
  let selected = null;

  const setStatus = (message, error = false) => {
    status.textContent = message;
    status.classList.toggle('is-error', error);
  };

  const readJSON = async (response) => {
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || 'The request could not be completed.');
    return data;
  };

  const uploadField = (name) => document.querySelector(`#upload-content-form [name="${name}"]`);

  const populateCatalogFields = (facts) => {
    const name = uploadField('Name');
    const type = uploadField('type');
    const genre = uploadField('genre');
    const detail = uploadField('detail');
    if (name) name.value = facts.title || '';
    if (type) type.value = facts.media_type || typeField.value;
    if (genre) genre.value = (facts.genres || []).join(',').slice(0, 30);
    if (detail) detail.value = (facts.overview || '').slice(0, 1000);

    const episodeTitle = uploadField('title');
    const episodeContent = uploadField('content');
    if (facts.media_type === 'movie') {
      if (episodeTitle) episodeTitle.value = facts.title || '';
      if (episodeContent) episodeContent.value = facts.overview || '';
    }
  };

  const chooseResult = async (id, mediaType) => {
    setStatus('Loading TMDB details and credits…');
    selectedNode.hidden = true;
    enrichmentNode.hidden = true;
    const template = root.dataset.detailsTemplate;
    const detailsUrl = template.replace(/movie\/0\/$/, `${mediaType}/${id}/`);
    try {
      const facts = await readJSON(await fetch(detailsUrl, { headers: { Accept: 'application/json' } }));
      selected = facts;
      metadataInput.value = JSON.stringify({ media_type: facts.media_type, tmdb_id: facts.tmdb_id });
      populateCatalogFields(facts);
      byId('tmdb-selected-title').textContent = `${facts.title || 'Untitled'} · ${facts.release_date || 'Date unavailable'}`;
      byId('tmdb-selected-facts').textContent = [
        (facts.genres || []).join(', '),
        facts.runtime ? `${facts.runtime} min` : (facts.episode_run_time || []).length ? `Episodes: ${(facts.episode_run_time || []).join(', ')} min` : '',
        facts.original_language ? `Language: ${facts.original_language}` : '',
      ].filter(Boolean).join(' · ');
      const directors = (facts.crew || []).filter((person) => ['Director', 'Creator'].includes(person.job));
      const castNames = (facts.cast || []).slice(0, 6).map((person) => person.name);
      byId('tmdb-selected-credits').textContent = [
        directors.length ? `Director/creator: ${directors.map((person) => person.name).join(', ')}` : '',
        castNames.length ? `Cast: ${castNames.join(', ')}` : '',
      ].filter(Boolean).join(' · ');
      const seasonCount = (facts.seasons || []).length;
      byId('tmdb-selected-seasons').textContent = mediaType === 'series'
        ? `${seasonCount} season${seasonCount === 1 ? '' : 's'} · ${(facts.seasons || []).reduce((total, season) => total + (season.episodes || []).length, 0)} episodes loaded`
        : '';
      const poster = byId('tmdb-poster-preview');
      if (facts.poster_url) {
        poster.src = facts.poster_url;
        poster.hidden = false;
      } else {
        poster.removeAttribute('src');
        poster.hidden = true;
      }
      const backdrop = byId('tmdb-backdrop-preview');
      if (facts.backdrop_url) {
        backdrop.src = facts.backdrop_url;
        backdrop.hidden = false;
      } else {
        backdrop.removeAttribute('src');
        backdrop.hidden = true;
      }
      selectedNode.hidden = false;
      enrichButton.disabled = false;
      setStatus('Title selected. Review the factual information, then request optional AI enrichment.');
    } catch (error) {
      selected = null;
      metadataInput.value = '';
      setStatus(error.message, true);
    }
  };

  const search = async () => {
    const query = queryField.value.trim();
    if (!query) {
      setStatus('Enter a title to search.', true);
      queryField.focus();
      return;
    }
    const params = new URLSearchParams({ query, type: typeField.value });
    if (yearField.value) params.set('year', yearField.value);
    resultsNode.replaceChildren();
    setStatus('Searching TMDB…');
    searchButton.disabled = true;
    selected = null;
    metadataInput.value = '';
    try {
      const data = await readJSON(await fetch(`${root.dataset.searchUrl}?${params}`, { headers: { Accept: 'application/json' } }));
      if (!data.results.length) {
        setStatus('No matches found. Try another title or year.');
        return;
      }
      const fragment = document.createDocumentFragment();
      for (const result of data.results) {
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'cf-tmdb-result';
        button.addEventListener('click', () => chooseResult(result.id, result.media_type));
        if (result.poster_url) {
          const image = document.createElement('img');
          image.src = result.poster_url;
          image.alt = '';
          image.loading = 'lazy';
          button.append(image);
        } else {
          const fallback = document.createElement('span');
          fallback.className = 'cf-tmdb-result-fallback';
          fallback.textContent = 'No poster';
          button.append(fallback);
        }
        const copy = document.createElement('span');
        copy.className = 'cf-tmdb-result-copy';
        const title = document.createElement('strong');
        title.textContent = result.title || 'Untitled';
        const date = document.createElement('small');
        date.textContent = result.release_date || 'Release date unavailable';
        copy.append(title, date);
        button.append(copy);
        fragment.append(button);
      }
      resultsNode.append(fragment);
      setStatus(`${data.results.length} match${data.results.length === 1 ? '' : 'es'} found. Select the correct title.`);
    } catch (error) {
      setStatus(error.message, true);
    } finally {
      searchButton.disabled = false;
    }
  };

  const fillEnrichment = (data) => {
    const scalarFields = ['short_description', 'semantic_description', 'mood'];
    const listFields = ['themes', 'keywords', 'story_elements', 'content_tags', 'recommendation_context'];
    for (const field of scalarFields) {
      const input = uploadField(`ai_${field}`);
      if (input) input.value = data[field] || '';
    }
    for (const field of listFields) {
      const input = uploadField(`ai_${field}`);
      if (input) input.value = (data[field] || []).join(', ');
    }
    enrichmentNode.hidden = false;
  };

  searchButton.addEventListener('click', search);
  queryField.addEventListener('keydown', (event) => {
    if (event.key === 'Enter') {
      event.preventDefault();
      search();
    }
  });
  enrichButton.addEventListener('click', async () => {
    if (!selected) return;
    enrichButton.disabled = true;
    setStatus('Gemma is generating semantic metadata…');
    try {
      const csrf = document.querySelector('#upload-content-form [name="csrfmiddlewaretoken"]')?.value;
      const response = await fetch(root.dataset.enrichUrl, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf, Accept: 'application/json' },
        body: JSON.stringify({ type: selected.media_type, tmdb_id: selected.tmdb_id }),
      });
      const result = await readJSON(response);
      fillEnrichment(result.enrichment);
      setStatus('AI enrichment is ready. Edit any field before saving.');
    } catch (error) {
      setStatus(error.message, true);
    } finally {
      enrichButton.disabled = false;
    }
  });
})();
