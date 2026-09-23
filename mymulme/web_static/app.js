// MyMulMe Frontend Application — Light macOS Aesthetic
(function() {
  'use strict';

  // --- State ---
   
  const state = {
    view: 'library', // library, notes-filter, semantic, face, hybrid, indexing, diagnostics
    page: 1,
    pageSize: 60,
    totalPages: 1,
    totalCount: 0,
    folder: '',
    tag: '',
    search: '',
    hasNotes: null,
    selectedId: null,
    selectedIds: new Set(),
    selectedFaceIds: new Set(),
    referenceFaces: [],
    peopleQuery: null,
    driveMounted: false,
    hybridSelectedFace: null, // { photo_id, face_id, name }
    hybridTargetMode: 'upload', // 'upload' or 'library'
    hybridUploadedFile: null,
    faceSearchMode: 'library',
    indexingTimer: null,
    currentItems: [], // currently rendered photos (for slideshow & lightbox)
    currentUser: null,
    authToken: localStorage.getItem('mymulme_token') || '',
    authMode: 'login', // 'login' or 'register'
    userFindFile: null,
    slideshow: {
      active: false,
      currentIndex: 0,
      isPlaying: false,
      intervalId: null,
      intervalDuration: 3500,
    },
  };

  // --- DOM Elements ---
  const elements = {
    photoGrid: document.getElementById('photoGrid'),
    viewTitle: document.getElementById('viewTitle'),
    viewSubtitle: document.getElementById('viewSubtitle'),
    totalPhotosCount: document.getElementById('totalPhotosCount'),
    pageIndicator: document.getElementById('pageIndicator'),
    prevPageBtn: document.getElementById('prevPageBtn'),
    nextPageBtn: document.getElementById('nextPageBtn'),
    paginationBar: document.getElementById('paginationBar'),
    quickSearchInput: document.getElementById('quickSearchInput'),
    quickSearchClear: document.getElementById('quickSearchClear'),
    driveStatusPill: document.getElementById('driveStatusPill'),
    driveWarningBanner: document.getElementById('driveWarningBanner'),
    bannerDismissBtn: document.getElementById('bannerDismissBtn'),
    appTitleGroup: document.querySelector('.app-title-group'),
    foldersList: document.getElementById('foldersList'),
    sidebarTagsList: document.getElementById('sidebarTagsList'),
    searchControlsPanel: document.getElementById('searchControlsPanel'),
    semanticSearchForm: document.getElementById('semanticSearchForm'),
    faceSearchForm: document.getElementById('faceSearchForm'),
    multiSearchForm: document.getElementById('multiSearchForm'),
    semanticQueryInput: document.getElementById('semanticQueryInput'),
    runSemanticSearchBtn: document.getElementById('runSemanticSearchBtn'),
    faceDropzone: document.getElementById('faceDropzone'),
    faceFileInput: document.getElementById('faceFileInput'),
    faceFileNamePreview: document.getElementById('faceFileNamePreview'),
    runFaceUploadBtn: document.getElementById('runFaceUploadBtn'),
    selectedFaceLabel: document.getElementById('selectedFaceLabel'),
    searchSelectedFaceBtn: document.getElementById('searchSelectedFaceBtn'),
    multiObjectActionInput: document.getElementById('multiObjectActionInput'),
    hybridBetaSlider: document.getElementById('hybridBetaSlider'),
    betaValueLabel: document.getElementById('betaValueLabel'),
    hybridModeUploadBtn: document.getElementById('hybridModeUploadBtn'),
    hybridModeLibraryBtn: document.getElementById('hybridModeLibraryBtn'),
    hybridUploadTargetSection: document.getElementById('hybridUploadTargetSection'),
    hybridLibraryTargetSection: document.getElementById('hybridLibraryTargetSection'),
    hybridDropzone: document.getElementById('hybridDropzone'),
    hybridFaceFileInput: document.getElementById('hybridFaceFileInput'),
    hybridUploadPrompt: document.getElementById('hybridUploadPrompt'),
    hybridUploadPreview: document.getElementById('hybridUploadPreview'),
    hybridUploadThumb: document.getElementById('hybridUploadThumb'),
    hybridUploadFileName: document.getElementById('hybridUploadFileName'),
    clearHybridUploadBtn: document.getElementById('clearHybridUploadBtn'),
    hybridSelectedFaceDisplay: document.getElementById('hybridSelectedFaceDisplay'),
    pickHybridFaceBtn: document.getElementById('pickHybridFaceBtn'),
    runHybridSearchBtn: document.getElementById('runHybridSearchBtn'),
    indexingPanel: document.getElementById('indexingPanel'),
    diagnosticsPanel: document.getElementById('diagnosticsPanel'),
    galleryView: document.getElementById('galleryView'),
    galleryEmptyState: document.getElementById('galleryEmptyState'),
    emptyTitle: document.getElementById('emptyTitle'),
    emptyMessage: document.getElementById('emptyMessage'),
    searchInfoBar: document.getElementById('searchInfoBar'),
    searchInfoText: document.getElementById('searchInfoText'),
    startSlideshowBtn: document.getElementById('startSlideshowBtn'),
    startSlideshowLabel: document.getElementById('startSlideshowLabel'),
    toolbarSlideshowBtn: document.getElementById('toolbarSlideshowBtn'),
    clearSearchBtn: document.getElementById('clearSearchBtn'),
    macInspector: document.getElementById('macInspector'),
    toggleInspectorBtn: document.getElementById('toggleInspectorBtn'),
    closeInspectorBtn: document.getElementById('closeInspectorBtn'),
    inspectorEmpty: document.getElementById('inspectorEmpty'),
    inspectorDetails: document.getElementById('inspectorDetails'),
    inspImg: document.getElementById('inspImg'),
    inspDriveBadge: document.getElementById('inspDriveBadge'),
    inspFilename: document.getElementById('inspFilename'),
    inspFolder: document.getElementById('inspFolder'),
    inspDimensions: document.getElementById('inspDimensions'),
    inspSize: document.getElementById('inspSize'),
    inspSemanticState: document.getElementById('inspSemanticState'),
    inspFaceCount: document.getElementById('inspFaceCount'),
    inspFacesSection: document.getElementById('inspFacesSection'),
    inspFacesList: document.getElementById('inspFacesList'),
    inspTagChips: document.getElementById('inspTagChips'),
    inspNewTagInput: document.getElementById('inspNewTagInput'),
    inspAddTagBtn: document.getElementById('inspAddTagBtn'),
    inspNotesTextarea: document.getElementById('inspNotesTextarea'),
    saveNotesBtn: document.getElementById('saveNotesBtn'),
    notesSavedIndicator: document.getElementById('notesSavedIndicator'),
    findSimilarSemanticBtn: document.getElementById('findSimilarSemanticBtn'),
    inspAnalyzeSceneBtn: document.getElementById('inspAnalyzeSceneBtn'),
    // Scene Explorer Elements
    sceneExplorerModal: document.getElementById('sceneExplorerModal'),
    sceneScanLine: document.getElementById('sceneScanLine'),
    sceneTitle: document.getElementById('sceneTitle'),
    sceneModelBadge: document.getElementById('sceneModelBadge'),
    sceneProgressTracker: document.getElementById('sceneProgressTracker'),
    sceneStatusDot: document.getElementById('sceneStatusDot'),
    sceneStatusText: document.getElementById('sceneStatusText'),
    sceneMaskToggle: document.getElementById('sceneMaskToggle'),
    sceneLabelToggle: document.getElementById('sceneLabelToggle'),
    sceneConfToggle: document.getElementById('sceneConfToggle'),
    sceneRetryBtn: document.getElementById('sceneRetryBtn'),
    sceneCloseBtn: document.getElementById('sceneCloseBtn'),
    sceneViewportStage: document.getElementById('sceneViewportStage'),
    sceneCanvasContainer: document.getElementById('sceneCanvasContainer'),
    sceneImg: document.getElementById('sceneImg'),
    sceneSvgOverlay: document.getElementById('sceneSvgOverlay'),
    sceneFilenameHUD: document.getElementById('sceneFilenameHUD'),
    sceneDimsHUD: document.getElementById('sceneDimsHUD'),
    sceneSubjectsCountHUD: document.getElementById('sceneSubjectsCountHUD'),
    sceneQualityHUD: document.getElementById('sceneQualityHUD'),
    sceneStageLoader: document.getElementById('sceneStageLoader'),
    sceneLoaderText: document.getElementById('sceneLoaderText'),
    sceneStageError: document.getElementById('sceneStageError'),
    sceneErrorDetail: document.getElementById('sceneErrorDetail'),
    sceneErrorRetryBtn: document.getElementById('sceneErrorRetryBtn'),
    sceneResultsRail: document.getElementById('sceneResultsRail'),
    railSubjectTitle: document.getElementById('railSubjectTitle'),
    railMatchCount: document.getElementById('railMatchCount'),
    railHint: document.getElementById('railHint'),
    railLoading: document.getElementById('railLoading'),
    railResultsList: document.getElementById('railResultsList'),
    sceneResultsSheet: document.getElementById('sceneResultsSheet'),
    sheetDragHandle: document.getElementById('sheetDragHandle'),
    sheetSubjectTitle: document.getElementById('sheetSubjectTitle'),
    sheetMatchCount: document.getElementById('sheetMatchCount'),
    sheetToggleBtn: document.getElementById('sheetToggleBtn'),
    sheetResultsList: document.getElementById('sheetResultsList'),
    selectionActions: document.getElementById('selectionActions'),
    selectedCountLabel: document.getElementById('selectedCountLabel'),
    bulkTagBtn: document.getElementById('bulkTagBtn'),
    clearSelectionBtn: document.getElementById('clearSelectionBtn'),
    bulkTagModal: document.getElementById('bulkTagModal'),
    bulkTagsInput: document.getElementById('bulkTagsInput'),
    confirmBulkTagBtn: document.getElementById('confirmBulkTagBtn'),
    slideshowOverlay: document.getElementById('slideshowOverlay'),
    slideshowProgressLine: document.getElementById('slideshowProgressLine'),
    slideshowCounter: document.getElementById('slideshowCounter'),
    slideshowFilename: document.getElementById('slideshowFilename'),
    slideshowScoreBadge: document.getElementById('slideshowScoreBadge'),
    slideshowPlayPauseBtn: document.getElementById('slideshowPlayPauseBtn'),
    slideshowPlayIcon: document.getElementById('slideshowPlayIcon'),
    slideshowPauseIcon: document.getElementById('slideshowPauseIcon'),
    slideshowPlayText: document.getElementById('slideshowPlayText'),
    slideshowFullscreenBtn: document.getElementById('slideshowFullscreenBtn'),
    closeSlideshowBtn: document.getElementById('closeSlideshowBtn'),
    slideshowPrevBtn: document.getElementById('slideshowPrevBtn'),
    slideshowNextBtn: document.getElementById('slideshowNextBtn'),
    slideshowImg: document.getElementById('slideshowImg'),
    slideshowFilmstrip: document.getElementById('slideshowFilmstrip'),
    indexProgressBar: document.getElementById('indexProgressBar'),
    indexProgressCount: document.getElementById('indexProgressCount'),
    indexSpeed: document.getElementById('indexSpeed'),
    indexTimePerImg: document.getElementById('indexTimePerImg'),
    indexEta: document.getElementById('indexEta'),
    indexingStageBadge: document.getElementById('indexingStageBadge'),
    nodeGrid48: document.getElementById('nodeGrid48'),
    startIndexingBtn: document.getElementById('startIndexingBtn'),
    cancelIndexingBtn: document.getElementById('cancelIndexingBtn'),
    indexFolderInput: document.getElementById('indexFolderInput'),
    useDefaultFolderBtn: document.getElementById('useDefaultFolderBtn'),
    diagnosticsTbody: document.getElementById('diagnosticsTbody'),
    refreshDiagBtn: document.getElementById('refreshDiagBtn'),
    refreshLibraryBtn: document.getElementById('refreshLibraryBtn'),
    // User Auth & Workspace Elements
    userProfilePill: document.getElementById('userProfilePill'),
    userProfileName: document.getElementById('userProfileName'),
    authBtn: document.getElementById('authBtn'),
    authModal: document.getElementById('authModal'),
    authModalTitle: document.getElementById('authModalTitle'),
    tabSignIn: document.getElementById('tabSignIn'),
    tabRegister: document.getElementById('tabRegister'),
    authForm: document.getElementById('authForm'),
    fullNameGroup: document.getElementById('fullNameGroup'),
    authFullName: document.getElementById('authFullName'),
    authUsername: document.getElementById('authUsername'),
    authPassword: document.getElementById('authPassword'),
    authOtp: document.getElementById('authOtp'),
    authErrorMsg: document.getElementById('authErrorMsg'),
    authSubmitBtn: document.getElementById('authSubmitBtn'),
    userPortalSidebarSection: document.getElementById('userPortalSidebarSection'),
    navUserFindMe: document.getElementById('navUserFindMe'),
    navUserPhotos: document.getElementById('navUserPhotos'),
    userPhotosCount: document.getElementById('userPhotosCount'),
    userFindMePanel: document.getElementById('userFindMePanel'),
    userPhotosPanel: document.getElementById('userPhotosPanel'),
    userFindDropzone: document.getElementById('userFindDropzone'),
    userFindFileInput: document.getElementById('userFindFileInput'),
    userFindPrompt: document.getElementById('userFindPrompt'),
    userFindPreview: document.getElementById('userFindPreview'),
    userFindThumb: document.getElementById('userFindThumb'),
    userFindFileName: document.getElementById('userFindFileName'),
    runUserFindMeBtn: document.getElementById('runUserFindMeBtn'),
    clearUserFindBtn: document.getElementById('clearUserFindBtn'),
    userUploadTriggerBtn: document.getElementById('userUploadTriggerBtn'),
    userPhotoUploadInput: document.getElementById('userPhotoUploadInput'),
    userUploadsEmpty: document.getElementById('userUploadsEmpty'),
    userPhotoGrid: document.getElementById('userPhotoGrid'),
  };

  // --- Initialize 48 Node Grid ---
  function initNodeGrid() {
    elements.nodeGrid48.innerHTML = '';
    for (let i = 0; i < 48; i++) {
      const cell = document.createElement('div');
      cell.className = 'node-cell pending';
      cell.id = `node-cell-${i}`;
      elements.nodeGrid48.appendChild(cell);
    }
  }

  async function readJsonResponse(res) {
    const text = await res.text();
    try { return JSON.parse(text); }
    catch (_) {
      throw new Error(res.ok
        ? 'The server returned an invalid response. Refresh and try again.'
        : `Request failed (HTTP ${res.status}). Check the server log and restart with ./run.sh web.`);
    }
  }

  // --- API Client ---
  async function api(path, options = {}) {
    try {
      const headers = Object.assign({}, options.headers || {});
      if (state.authToken && !headers['Authorization']) {
        headers['Authorization'] = `Bearer ${state.authToken}`;
      }
      const fetchOpts = Object.assign({}, options, { headers });
      const res = await fetch(path, fetchOpts);
      if (!res.ok) {
        let msg = `HTTP ${res.status}`;
        try {
          const err = await readJsonResponse(res);
          msg = err.detail || msg;
        } catch (_) {}
        throw new Error(msg);
      }
      return await readJsonResponse(res);
    } catch (err) {
      console.error(`API Error on ${path}:`, err);
      throw err;
    }
  }

  // --- App Initialization ---
  async function init() {
    initNodeGrid();
    setupEventListeners();
    setupAuthListeners();
    setupUserPortalListeners();
    await checkAuth();
    await checkStatus();
    await loadFolders();
    await loadTags();
    await loadPhotos();
  }

  // --- User Authentication & Session Management ---
  async function checkAuth() {
    try {
      const res = await api('/api/auth/me');
      if (res && res.authenticated && res.user) {
        state.currentUser = res.user;
        updateAuthUI();
      } else {
        state.currentUser = null;
        state.authToken = '';
        localStorage.removeItem('mymulme_token');
        updateAuthUI();
      }
    } catch (_) {
      state.currentUser = null;
      updateAuthUI();
    }
  }

  function updateAuthUI() {
    const u = state.currentUser;
    const indexingNav = document.querySelector('[data-view="indexing"]');
    const diagnosticsNav = document.querySelector('[data-view="diagnostics"]');
    const approvalsLink = document.getElementById('userApprovalsLink');
    if (approvalsLink) approvalsLink.style.display = u && u.role === 'admin' ? 'inline-flex' : 'none';
    const checkDriveBtn = document.getElementById('checkDriveBtn');
    if (checkDriveBtn) checkDriveBtn.style.display = u && u.role === 'admin' ? 'inline-flex' : 'none';

    if (u) {
      elements.userProfileName.textContent = u.full_name || u.username;
      elements.userProfilePill.title = `Role: ${u.role}`;
      elements.userProfilePill.className = `status-pill user-pill ${u.role === 'admin' ? 'admin-pill' : ''}`;
      elements.authBtn.textContent = 'Sign Out';
      elements.authBtn.className = 'mac-btn sm ghost';

      // Role-based visibility
      const isAdmin = u.role === 'admin';
      if (indexingNav) indexingNav.style.display = isAdmin ? 'flex' : 'none';
      if (diagnosticsNav) diagnosticsNav.style.display = isAdmin ? 'flex' : 'none';

      if (!isAdmin && (state.view === 'indexing' || state.view === 'diagnostics')) {
        switchView('library');
      }
    } else {
      elements.userProfileName.textContent = 'Guest';
      elements.userProfilePill.className = 'status-pill user-pill';
      elements.authBtn.textContent = 'Sign In';
      elements.authBtn.className = 'mac-btn sm secondary';

      // Guest defaults: allow standalone inspection/diagnostics for local use
      if (indexingNav) indexingNav.style.display = 'flex';
      if (diagnosticsNav) diagnosticsNav.style.display = 'flex';
    }
  }

  function setupAuthListeners() {
    if (elements.authBtn) {
      if (elements.authBtn) elements.authBtn.addEventListener('click', async () => {
        if (state.currentUser) {
          try {
            await api('/api/auth/logout', { method: 'POST' });
          } catch (_) {}
          state.currentUser = null;
          state.authToken = '';
          localStorage.removeItem('mymulme_token');
          updateAuthUI();
          if (state.view === 'indexing' || state.view === 'diagnostics' || state.view === 'user-photos') {
            switchView('library');
          }
        } else {
          openAuthModal('login');
        }
      });
    }

    if (elements.tabSignIn) {
      if (elements.tabSignIn) elements.tabSignIn.addEventListener('click', () => setAuthTab('login'));
    }
    if (elements.tabRegister) {
      if (elements.tabRegister) elements.tabRegister.addEventListener('click', () => setAuthTab('register'));
    }

    if (elements.authForm) {
      if (elements.authForm) elements.authForm.addEventListener('submit', (e) => {
        e.preventDefault();
        submitAuthForm();
      });
    }

    if (elements.authSubmitBtn) {
      if (elements.authSubmitBtn) elements.authSubmitBtn.addEventListener('click', (e) => {
        e.preventDefault();
        submitAuthForm();
      });
    }
  }

  function openAuthModal(mode) {
    if (!elements.authModal) return;
    setAuthTab(mode || 'login');
    if (elements.authErrorMsg) {
      if (elements.authErrorMsg) elements.authErrorMsg.style.display =  'none';
      elements.authErrorMsg.textContent = '';
    }
    if (elements.authUsername) elements.authUsername.value = '';
    if (elements.authPassword) elements.authPassword.value = '';
    if (elements.authFullName) elements.authFullName.value = '';
    if (typeof elements.authModal.showModal === 'function') {
      elements.authModal.showModal();
    } else {
      if (elements.authModal) elements.authModal.style.display =  'block';
    }
  }

  function setAuthTab(mode) {
    state.authMode = mode;
    if (elements.authErrorMsg) if (elements.authErrorMsg) elements.authErrorMsg.style.display =  'none';
    if (mode === 'login') {
      if (elements.tabSignIn) elements.tabSignIn.classList.add('active');
      if (elements.tabRegister) elements.tabRegister.classList.remove('active');
      if (elements.fullNameGroup) if (elements.fullNameGroup) elements.fullNameGroup.style.display =  'none';
      if (elements.authModalTitle) elements.authModalTitle.textContent = 'Sign In to MyMulMe';
      if (elements.authSubmitBtn) elements.authSubmitBtn.textContent = 'Sign In';
    } else {
      if (elements.tabRegister) elements.tabRegister.classList.add('active');
      if (elements.tabSignIn) elements.tabSignIn.classList.remove('active');
      if (elements.fullNameGroup) if (elements.fullNameGroup) elements.fullNameGroup.style.display =  'block';
      if (elements.authModalTitle) elements.authModalTitle.textContent = 'Create MyMulMe Account';
      if (elements.authSubmitBtn) elements.authSubmitBtn.textContent = 'Register';
    }
  }

  async function submitAuthForm() {
    const username = elements.authUsername ? elements.authUsername.value.trim() : '';
    const password = elements.authPassword ? elements.authPassword.value : '';
    const otp = elements.authOtp ? elements.authOtp.value.trim() : '';
    const fullName = elements.authFullName ? elements.authFullName.value.trim() : '';

    if (!username || !password) {
      if (elements.authErrorMsg) {
        elements.authErrorMsg.textContent = 'Please enter both username and password.';
        if (elements.authErrorMsg) elements.authErrorMsg.style.display =  'block';
      }
      return;
    }

    if (elements.authSubmitBtn) {
      elements.authSubmitBtn.disabled = true;
      elements.authSubmitBtn.textContent = state.authMode === 'login' ? 'Signing In...' : 'Registering...';
    }
    if (elements.authErrorMsg) {
      if (elements.authErrorMsg) elements.authErrorMsg.style.display =  'none';
    }

    try {
      if (state.authMode === 'login') {
        const res = await api('/api/auth/login', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ username, password, otp: otp || undefined }),
        });
        state.authToken = res.token || '';
        localStorage.removeItem('mymulme_token');
        state.currentUser = res.user;
        updateAuthUI();
        if (elements.authModal && typeof elements.authModal.close === 'function') {
          elements.authModal.close();
        }
        if (res.user.role === 'user') {
          switchView('user-find-me');
        }
      } else {
        await api('/api/auth/register', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ username, password, full_name: fullName, role: 'user' }),
        });
        const loginRes = await api('/api/auth/login', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ username, password }),
        });
        state.authToken = loginRes.token;
        localStorage.setItem('mymulme_token', loginRes.token);
        state.currentUser = loginRes.user;
        updateAuthUI();
        if (elements.authModal && typeof elements.authModal.close === 'function') {
          elements.authModal.close();
        }
        switchView('user-find-me');
      }
    } catch (err) {
      if (elements.authErrorMsg) {
        elements.authErrorMsg.textContent = err.message || 'Authentication failed.';
        if (elements.authErrorMsg) elements.authErrorMsg.style.display =  'block';
      }
    } finally {
      if (elements.authSubmitBtn) {
        elements.authSubmitBtn.disabled = false;
        elements.authSubmitBtn.textContent = state.authMode === 'login' ? 'Sign In' : 'Register';
      }
    }
  }

  // --- User Portal Listeners & Functions ---
  function setupUserPortalListeners() {
    // 1. Find My Photos (Face Matching)
    if (elements.userFindDropzone && elements.userFindFileInput) {
      if (elements.userFindDropzone) elements.userFindDropzone.addEventListener('click', (e) => {
        if (e.target.closest('#clearUserFindBtn')) return;
        elements.userFindFileInput.click();
      });

      if (elements.userFindDropzone) elements.userFindDropzone.addEventListener('dragover', (e) => {
        e.preventDefault();
        elements.userFindDropzone.classList.add('dragover');
      });

      if (elements.userFindDropzone) elements.userFindDropzone.addEventListener('dragleave', () => {
        elements.userFindDropzone.classList.remove('dragover');
      });

      if (elements.userFindDropzone) elements.userFindDropzone.addEventListener('drop', (e) => {
        e.preventDefault();
        elements.userFindDropzone.classList.remove('dragover');
        if (e.dataTransfer.files && e.dataTransfer.files.length) {
          handleUserFindFile(e.dataTransfer.files[0]);
        }
      });

      if (elements.userFindFileInput) elements.userFindFileInput.addEventListener('change', (e) => {
        if (e.target.files && e.target.files.length) {
          handleUserFindFile(e.target.files[0]);
        }
      });
    }

    if (elements.clearUserFindBtn) {
      if (elements.clearUserFindBtn) elements.clearUserFindBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        clearUserFindTarget();
      });
    }

    if (elements.runUserFindMeBtn) {
      if (elements.runUserFindMeBtn) elements.runUserFindMeBtn.addEventListener('click', executeUserFindMe);
    }

    // 2. Personal Photo Uploads
    if (elements.userUploadTriggerBtn && elements.userPhotoUploadInput) {
      if (elements.userUploadTriggerBtn) elements.userUploadTriggerBtn.addEventListener('click', () => {
        if (!state.currentUser) {
          openAuthModal('login');
          return;
        }
        elements.userPhotoUploadInput.click();
      });

      if (elements.userPhotoUploadInput) elements.userPhotoUploadInput.addEventListener('change', handleUserPhotoUploads);
    }
  }

  function handleUserFindFile(file) {
    if (!file || !file.type.startsWith('image/')) {
      alert('Please upload an image file (JPG, PNG, WebP).');
      return;
    }
    state.userFindFile = file;
    const reader = new FileReader();
    reader.onload = (ev) => {
      if (elements.userFindThumb) elements.userFindThumb.src = ev.target.result;
      if (elements.userFindFileName) elements.userFindFileName.textContent = file.name;
      if (elements.userFindPrompt) if (elements.userFindPrompt) elements.userFindPrompt.style.display =  'none';
      if (elements.userFindPreview) if (elements.userFindPreview) elements.userFindPreview.style.display =  'flex';
    };
    reader.readAsDataURL(file);
  }

  function clearUserFindTarget() {
    state.userFindFile = null;
    if (elements.userFindFileInput) elements.userFindFileInput.value = '';
    if (elements.userFindPrompt) if (elements.userFindPrompt) elements.userFindPrompt.style.display =  'block';
    if (elements.userFindPreview) if (elements.userFindPreview) elements.userFindPreview.style.display =  'none';
    if (elements.userFindThumb) elements.userFindThumb.src = '';
  }

  async function executeUserFindMe() {
    if (!state.currentUser) {
      openAuthModal('login');
      return;
    }
    const file = state.userFindFile || (elements.userFindFileInput && elements.userFindFileInput.files[0]);
    if (!file) {
      alert('Please select or drag a reference portrait photo first.');
      return;
    }

    const origBtnText = elements.runUserFindMeBtn.textContent;
    elements.runUserFindMeBtn.disabled = true;
    elements.runUserFindMeBtn.textContent = 'Matching Faces Across Library...';

    const formData = new FormData();
    formData.append('file', file);
    formData.append('k', '100');

    try {
      const res = await api('/api/user/find-my-photos', {
        method: 'POST',
        body: formData,
      });

      // Switch to gallery view to display matching results
      if (elements.userFindMePanel) if (elements.userFindMePanel) elements.userFindMePanel.style.display =  'none';
      if (elements.galleryView) elements.galleryView.style.display =  'block';
      if (elements.paginationBar) elements.paginationBar.style.display =  'flex';
      elements.viewTitle.textContent = 'My Matched Photos';
      elements.viewSubtitle.textContent = `${res.matched_count} matches found`;
      if (elements.searchInfoBar) elements.searchInfoBar.style.display =  'flex';
      const conf = Math.round((res.reference_detection_confidence || 1.0) * 100);
      elements.searchInfoText.textContent = `Found ${res.matched_count} photos matching your face (confidence ${conf}%)`;

      renderPhotos(res.results);
    } catch (err) {
      alert(`Face Matching Error: ${err.message}`);
    } finally {
      if (elements.runUserFindMeBtn) {
        elements.runUserFindMeBtn.disabled = false;
        elements.runUserFindMeBtn.textContent = origBtnText;
      }
    }
  }

  async function handleUserPhotoUploads(e) {
    const files = Array.from(e.target.files || []);
    if (!files.length) return;

    const originalText = elements.userUploadTriggerBtn.textContent;
    elements.userUploadTriggerBtn.disabled = true;

    for (let i = 0; i < files.length; i++) {
      const file = files[i];
      elements.userUploadTriggerBtn.textContent = `Uploading ${i + 1}/${files.length}...`;
      const fd = new FormData();
      fd.append('file', file);
      try {
        await api('/api/user/photos/upload', {
          method: 'POST',
          body: fd,
        });
      } catch (err) {
        console.error(`Failed to upload ${file.name}:`, err);
      }
    }

    elements.userUploadTriggerBtn.disabled = false;
    elements.userUploadTriggerBtn.textContent = originalText;
    elements.userPhotoUploadInput.value = '';

    await loadUserPhotos();
  }

  async function loadUserPhotos() {
    if (!state.currentUser) {
      if (elements.userUploadsEmpty) {
        if (elements.userUploadsEmpty) elements.userUploadsEmpty.style.display =  'block';
        elements.userUploadsEmpty.innerHTML = '<p>Please <strong style="cursor:pointer;color:var(--accent-blue);" id="signInPromptLink">Sign In</strong> to view and upload personal photos.</p>';
        const link = document.getElementById('signInPromptLink');
        if (link) link.addEventListener('click', () => openAuthModal('login'));
      }
      if (elements.userPhotoGrid) elements.userPhotoGrid.innerHTML = '';
      if (elements.userPhotosCount) elements.userPhotosCount.textContent = '0';
      return;
    }

    try {
      const data = await api('/api/user/photos');
      const photos = data.photos || [];
      if (elements.userPhotosCount) elements.userPhotosCount.textContent = photos.length;

      if (!photos.length) {
        if (elements.userUploadsEmpty) {
          if (elements.userUploadsEmpty) elements.userUploadsEmpty.style.display =  'block';
          elements.userUploadsEmpty.innerHTML = '<p>You have not uploaded any photos yet. Click <strong>+ Upload New Photos</strong> to begin.</p>';
        }
        if (elements.userPhotoGrid) elements.userPhotoGrid.innerHTML = '';
        return;
      }

      if (elements.userUploadsEmpty) if (elements.userUploadsEmpty) elements.userUploadsEmpty.style.display =  'none';
      if (elements.userPhotoGrid) {
        elements.userPhotoGrid.innerHTML = '';
        const fragment = document.createDocumentFragment();
        photos.forEach(photo => {
          const card = document.createElement('div');
          card.className = 'photo-card';
          card.dataset.id = photo.id;

          card.innerHTML = `
            <div class="card-thumb-wrap">
              <img class="card-thumb" src="${photo.thumb_url}" loading="lazy" alt="${escapeHtml(photo.filename)}" onerror="this.src='/static/placeholder.svg'">
            </div>
            <div class="card-info">
              <div class="card-filename" title="${escapeHtml(photo.filename)}">${escapeHtml(photo.filename)}</div>
              <div class="card-tags"><span class="card-tag-pill">My Upload</span></div>
            </div>
          `;

          card.addEventListener('click', (e) => onPhotoClick(photo.id, e));
          card.addEventListener('dblclick', () => openLightbox(photo.id, photo.filename));
          fragment.appendChild(card);
        });
        elements.userPhotoGrid.appendChild(fragment);
      }
    } catch (err) {
      if (elements.userUploadsEmpty) {
        if (elements.userUploadsEmpty) elements.userUploadsEmpty.style.display =  'block';
        elements.userUploadsEmpty.innerHTML = `<p>Error loading photos: ${escapeHtml(err.message)}</p>`;
      }
    }
  }

  // --- Status & Diagnostics ---
  document.getElementById('checkDriveBtn')?.addEventListener('click', async event => {
    const button = event.currentTarget;
    button.disabled = true;
    button.textContent = 'Checking…';
    try {
      let result = await api('/api/drive/status');
      if (!result.mounted && result.can_mount) result = await api('/api/drive/mount', {method: 'POST'});
      await checkStatus();
      elements.driveStatusPill.title = result.message;
      button.textContent = result.mounted ? 'Drive ready' : 'Retry drive';
      if (!result.mounted) alert(result.message);
      if (result.mounted) document.querySelectorAll('img').forEach(img => {
        if (img.src.includes('/api/photos/')) img.src = img.src.split('?')[0] + '?refresh=' + Date.now();
      });
    } catch (error) {
      button.textContent = 'Retry drive';
      elements.driveStatusPill.title = error.message;
      alert(error.message);
    } finally { button.disabled = false; }
  });
  async function checkStatus() {
    try {
      const data = await api('/api/status');
      state.driveMounted = data.external_drive.mounted;
      elements.driveStatusPill.title = data.external_drive.message || data.external_drive.path;
      elements.totalPhotosCount.textContent = Number(data.database.total_photos).toLocaleString();

      if (state.driveMounted) {
        elements.driveStatusPill.className = 'status-pill drive-pill mounted';
        elements.driveStatusPill.innerHTML = '<span class="status-dot"></span><span class="status-text">Drive Mounted</span>';
        if (elements.driveWarningBanner) elements.driveWarningBanner.style.display =  'none';
      } else {
        elements.driveStatusPill.className = 'status-pill drive-pill unmounted';
        elements.driveStatusPill.innerHTML = '<span class="status-dot"></span><span class="status-text">Drive Offline</span>';
        if (elements.driveWarningBanner) elements.driveWarningBanner.style.display =  'flex';
      }
    } catch (err) {
      elements.driveStatusPill.className = 'status-pill drive-pill unmounted';
      elements.driveStatusPill.innerHTML = '<span class="status-dot"></span><span class="status-text">Error</span>';
    }
  }

  // --- Folders & Tags ---
  async function loadFolders() {
    try {
      const folders = await api('/api/folders');
      let html = '<div class="sub-item all-folders active" data-folder="">All Folders</div>';
      folders.forEach(f => {
        const name = f.split('/').pop() || f;
        html += `<div class="sub-item" data-folder="${escapeHtml(f)}" title="${escapeHtml(f)}">${escapeHtml(name)}</div>`;
      });
      elements.foldersList.innerHTML = html;
    } catch (err) {
      elements.foldersList.innerHTML = '<div class="empty-state-sm">Could not load folders</div>';
    }
  }

  async function loadTags() {
    try {
      const tags = await api('/api/tags');
      if (!tags.length) {
        elements.sidebarTagsList.innerHTML = '<div class="empty-state-sm">No tags created yet</div>';
        return;
      }
      let html = '';
      tags.forEach(t => {
        html += `<div class="sub-item tag-item" data-tag="${escapeHtml(t.name)}">
          <span># ${escapeHtml(t.name)}</span>
          <span class="count-badge">${t.count}</span>
        </div>`;
      });
      elements.sidebarTagsList.innerHTML = html;
    } catch (err) {
      elements.sidebarTagsList.innerHTML = '<div class="empty-state-sm">Error loading tags</div>';
    }
  }

  // --- Load Photos & Render Grid ---
  async function loadPhotos() {
    if (elements.galleryEmptyState) elements.galleryEmptyState.style.display =  'none';
    elements.photoGrid.innerHTML = '<div class="empty-state"><p>Loading photo collection...</p></div>';

    let url = `/api/photos?page=${state.page}&page_size=${state.pageSize}`;
    if (state.folder) url += `&folder=${encodeURIComponent(state.folder)}`;
    if (state.tag) url += `&tag=${encodeURIComponent(state.tag)}`;
    if (state.hasNotes !== null) url += `&has_notes=${state.hasNotes}`;
    if (state.search) url += `&search=${encodeURIComponent(state.search)}`;

    try {
      const data = await api(url);
      state.totalCount = data.total;
      state.totalPages = data.total_pages;

      updateToolbarStats();
      renderPhotos(data.items);
    } catch (err) {
      elements.photoGrid.innerHTML = '';
      showEmptyState('Error Loading Library', err.message);
    }
  }

  window.renderPhotos = renderPhotos;
  function renderPhotos(items) {
    state.currentItems = items || [];
    elements.photoGrid.innerHTML = '';

    if (elements.startSlideshowLabel) {
      elements.startSlideshowLabel.textContent = `Slideshow (${state.currentItems.length} Photos)`;
    }

    if (!items.length) {
      showEmptyState('No Photos Found', 'No photos match your current view or filter criteria.');
      return;
    }

    const fragment = document.createDocumentFragment();
    items.forEach(photo => {
      const card = document.createElement('div');
      card.className = `photo-card ${state.selectedId === photo.id ? 'selected' : ''}`;
      card.dataset.id = photo.id;

      let scoreBadge = '';
      if (photo.tier) {
        scoreBadge = `<span class="card-score-badge">${escapeHtml(photo.tier === 'high_confidence' ? 'Strong similarity · review' : photo.tier === 'confirmed' ? 'Confirmed' : 'Possible match')}</span>`;
      } else if (photo.score !== undefined) {
        scoreBadge = `<span class="card-score-badge">${(photo.score * 100).toFixed(1)}%</span>`;
      } else if (photo.total_score !== undefined) {
        scoreBadge = `<span class="card-score-badge">Match: ${photo.total_score.toFixed(2)}</span>`;
      }

      let tagPills = '';
      if (photo.tags && photo.tags.length) {
        tagPills = `<div class="card-tags">${photo.tags.slice(0, 3).map(t => `<span class="card-tag-pill">#${escapeHtml(t)}</span>`).join('')}</div>`;
      }

      card.innerHTML = `
        <div class="card-thumb-wrap">
          <img class="card-thumb" src="${photo.thumb_url}" loading="lazy" alt="${escapeHtml(photo.filename)}" onerror="this.src='/static/placeholder.svg'">
          ${scoreBadge}
          <button class="card-scene-btn" type="button" title="Analyze Scene" aria-label="Analyze Scene">
            <svg class="icon" viewBox="0 0 24 24" style="width:11px;height:11px;stroke:currentColor;fill:none;stroke-width:2;"><circle cx="12" cy="12" r="10"/><circle cx="12" cy="12" r="4"/><line x1="4.93" y1="4.93" x2="9.17" y2="9.17"/><line x1="14.83" y1="14.83" x2="19.07" y2="19.07"/><line x1="14.83" y1="9.17" x2="19.07" y2="4.93"/><line x1="4.93" y1="19.07" x2="9.17" y2="14.83"/></svg>
            <span>Analyze</span>
          </button>
        </div>
        <div class="card-info">
          <div class="card-filename" title="${escapeHtml(photo.filename)}">${escapeHtml(photo.filename)}</div>
          ${tagPills}
        </div>
      `;

      if (state.peopleQuery && Array.isArray(photo.matched_faces) && photo.matched_faces.length) {
        const evidence = document.createElement('div');
        evidence.className = 'card-person-evidence';
        const status = document.createElement('span');
        status.setAttribute('role', 'status');
        status.textContent = 'Scene score describes the whole photo.';
        evidence.append(status);
        photo.matched_faces.forEach((match, index) => {
          const button = document.createElement('button');
          button.type = 'button';
          button.className = 'mac-btn sm secondary';
          button.textContent = `Check person ${index + 1}`;
          button.addEventListener('click', async (event) => {
            event.stopPropagation();
            button.disabled = true;
            status.textContent = 'Checking the selected person’s region…';
            try {
              const response = await fetch('/api/people/region-evidence', {
                method: 'POST', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ photo_id: photo.id, face_id: match.face_id, query: state.peopleQuery })
              });
              const result = await readJsonResponse(response);
              if (!response.ok) throw new Error(result.detail || 'Region check failed');
              status.textContent = `Person ${index + 1}: similarity ${result.scene_similarity.toFixed(2)} · ${result.ambiguous_region ? 'approximate crop' : 'person crop'} · not action proof`;
            } catch (error) { status.textContent = error.message; }
            finally { button.disabled = false; }
          });
          evidence.append(button);
        });
        card.append(evidence);
      }

      const sceneBtn = card.querySelector('.card-scene-btn');
      if (sceneBtn) {
        sceneBtn.addEventListener('click', (e) => {
          e.stopPropagation();
          openSceneExplorer(photo.id);
        });
      }

      card.addEventListener('click', (e) => onPhotoClick(photo.id, e));
      card.addEventListener('dblclick', (e) => {
        e.preventDefault();
        openLightbox(photo.id, photo.filename);
      });
      fragment.appendChild(card);
    });

    elements.photoGrid.appendChild(fragment);
  }

  function updateToolbarStats() {
    elements.pageIndicator.textContent = `Page ${state.page} of ${state.totalPages || 1}`;
    elements.prevPageBtn.disabled = state.page <= 1;
    elements.nextPageBtn.disabled = state.page >= state.totalPages;

    if (state.search) {
      elements.viewTitle.textContent = `Search: "${state.search}"`;
      elements.viewSubtitle.textContent = `${state.totalCount.toLocaleString()} matches`;
      if (elements.searchInfoBar) elements.searchInfoBar.style.display =  'flex';
      elements.searchInfoText.textContent = `Filtered by search: "${state.search}" (${state.totalCount} results)`;
    } else if (state.tag) {
      elements.viewTitle.textContent = `Tag: #${state.tag}`;
      elements.viewSubtitle.textContent = `${state.totalCount.toLocaleString()} photos`;
      if (elements.searchInfoBar) elements.searchInfoBar.style.display =  'flex';
      elements.searchInfoText.textContent = `Tagged with #${state.tag}`;
    } else if (state.folder) {
      const folderName = state.folder.split('/').pop() || state.folder;
      elements.viewTitle.textContent = `Folder: ${folderName}`;
      elements.viewSubtitle.textContent = `${state.totalCount.toLocaleString()} photos`;
      if (elements.searchInfoBar) elements.searchInfoBar.style.display =  'flex';
      elements.searchInfoText.textContent = `In folder: ${state.folder}`;
    } else if (state.hasNotes) {
      elements.viewTitle.textContent = 'Photos With Notes';
      elements.viewSubtitle.textContent = `${state.totalCount.toLocaleString()} photos`;
      if (elements.searchInfoBar) elements.searchInfoBar.style.display =  'none';
    } else {
      elements.viewTitle.textContent = 'All Photos';
      elements.viewSubtitle.textContent = `${state.totalCount.toLocaleString()} photos`;
      if (elements.searchInfoBar) elements.searchInfoBar.style.display =  'none';
    }
  }

  function showEmptyState(title, message) {
    elements.emptyTitle.textContent = title;
    elements.emptyMessage.textContent = message;
    if (elements.galleryEmptyState) elements.galleryEmptyState.style.display =  'flex';
  }

  // --- Photo Selection & Inspector ---
  async function onPhotoClick(photoId, event) {
    // Multi-selection with Command/Control or Shift
    if (event.metaKey || event.ctrlKey || event.shiftKey) {
      // Ensure previous single-selection is preserved in multi-selection set
      if (state.selectedId && !state.selectedIds.has(state.selectedId)) {
        state.selectedIds.add(state.selectedId);
      }
      if (state.selectedIds.has(photoId)) {
        state.selectedIds.delete(photoId);
      } else {
        state.selectedIds.add(photoId);
      }
      state.selectedId = photoId;
      updateMultiSelectUI();
      return;
    }

    state.selectedIds.clear();
    state.selectedIds.add(photoId);
    state.selectedId = photoId;
    updateMultiSelectUI();

    // Update selected card styling
    document.querySelectorAll('.photo-card').forEach(c => {
      c.classList.toggle('selected', parseInt(c.dataset.id, 10) === photoId);
    });

    await loadPhotoDetails(photoId);
    window.mymulmeSelectedPhotoId = photoId;
    if (window.innerWidth >= 1100) {
      elements.macInspector.classList.remove('collapsed');
      elements.toggleInspectorBtn.classList.add('active');
      elements.toggleInspectorBtn.setAttribute('aria-expanded', 'true');
    }
  }

  function updateMultiSelectUI() {
    if (state.selectedIds.size > 1) {
      if (elements.selectionActions) elements.selectionActions.style.display =  'flex';
      elements.selectedCountLabel.textContent = `${state.selectedIds.size} selected`;
      document.querySelectorAll('.photo-card').forEach(c => {
        const id = parseInt(c.dataset.id, 10);
        c.classList.toggle('selected', state.selectedIds.has(id));
      });
    } else {
      if (elements.selectionActions) elements.selectionActions.style.display =  'none';
    }
  }

  async function loadPhotoDetails(photoId) {
    try {
      const data = await api(`/api/photos/${photoId}`);
      if (elements.inspectorEmpty) elements.inspectorEmpty.style.display =  'none';
      if (elements.inspectorDetails) elements.inspectorDetails.style.display =  'block';

      elements.inspImg.src = data.thumb_url;
      elements.inspImg.dataset.fileUrl = data.file_url;
      elements.inspImg.dataset.filename = data.filename;

      if (data.file_exists) {
        elements.inspDriveBadge.className = 'preview-badge drive-mounted';
        elements.inspDriveBadge.textContent = 'Drive Mounted';
      } else {
        elements.inspDriveBadge.className = 'preview-badge drive-unmounted';
        elements.inspDriveBadge.textContent = 'Drive Offline';
      }

      elements.inspFilename.textContent = data.filename;
      elements.inspFolder.textContent = data.folder;
      elements.inspDimensions.textContent = `${data.width || '?'} x ${data.height || '?'}`;
      elements.inspSize.textContent = formatBytes(data.file_size);
      elements.inspSemanticState.textContent = data.indexed_semantic ? 'Indexed (1024-D)' : 'Not indexed';
      elements.inspFaceCount.textContent = `${data.faces.length} face${data.faces.length === 1 ? '' : 's'}`;

      // Render Detected Faces
      renderInspectorFaces(data.faces, photoId, data.filename);

      // Render Tags
      renderInspectorTags(data.tags, photoId);

      // Render Notes
      elements.inspNotesTextarea.value = data.notes;
      elements.notesSavedIndicator.classList.remove('visible');

      // Update Hybrid Search selector label
      state.hybridSelectedFace = {
        photo_id: photoId,
        face_id: data.faces.length ? data.faces[0].face_id : null,
        name: `${data.filename} (${data.faces.length} face${data.faces.length === 1 ? '' : 's'})`,
      };
      if (elements.hybridSelectedFaceDisplay) {
        elements.hybridSelectedFaceDisplay.textContent = state.hybridSelectedFace.name;
      }
      elements.selectedFaceLabel.textContent = data.filename;
      const faceReferencePreview = document.getElementById('faceReferencePreview');
      const faceReferenceThumb = document.getElementById('faceReferenceThumb');
      const faceReferenceDetail = document.getElementById('faceReferenceDetail');
      if (faceReferencePreview) faceReferencePreview.style.display = 'block';
      if (faceReferenceThumb) faceReferenceThumb.src = data.thumb_url;
      if (faceReferenceDetail) {
        faceReferenceDetail.textContent = data.faces.length
          ? `${data.faces.length} faces detected · choose each person below. All selected people must appear together.`
          : 'No indexed face found in this photo. Select another photo.';
      }
      const multiSelectedFaceDisplay = document.getElementById('multiSelectedFaceDisplay');
      const multiSelectedFaceMeta = document.getElementById('multiSelectedFaceMeta');
      const multiSelectedFaceThumb = document.getElementById('multiSelectedFaceThumb');
      if (multiSelectedFaceDisplay) multiSelectedFaceDisplay.textContent = data.filename;
      if (multiSelectedFaceMeta) multiSelectedFaceMeta.textContent = data.faces.length
        ? `${data.faces.length} faces detected · select people below`
        : 'No indexed face found in this photo.';
      if (multiSelectedFaceThumb) {
        multiSelectedFaceThumb.src = data.thumb_url;
        multiSelectedFaceThumb.style.display = 'block';
      }
      if (elements.searchSelectedFaceBtn) {
        if (data.faces.length > 0) {
          if (elements.searchSelectedFaceBtn) elements.searchSelectedFaceBtn.style.display =  'inline-flex';
          elements.searchSelectedFaceBtn.textContent = 'Find selected people';
        } else {
          if (elements.searchSelectedFaceBtn) elements.searchSelectedFaceBtn.style.display =  'none';
        }
      }
      state.referenceFaces = data.faces.map(face => ({ ...face, photo_id: photoId, thumb_url: data.thumb_url, width: data.width, height: data.height }));
      renderPeoplePicker();

    } catch (err) {
      console.error('Could not load photo detail:', err);
    }
  }

  function renderInspectorFaces(faces, photoId, filename) {
    if (!faces.length) {
      if (elements.inspFacesSection) elements.inspFacesSection.style.display =  'none';
      return;
    }
    if (elements.inspFacesSection) elements.inspFacesSection.style.display =  'block';
    let html = '';
    faces.forEach(f => {
      html += `
        <div class="face-action-chip">
          <span>Face #${f.face_no + 1} (${(f.det_score * 100).toFixed(0)}% conf)</span>
          <button class="mac-btn sm secondary search-this-face-btn" data-face-id="${f.face_id}" data-photo-id="${photoId}">
            Find Matching
          </button>
        </div>
      `;
    });
    elements.inspFacesList.innerHTML = html;

    // Attach click listeners
    elements.inspFacesList.querySelectorAll('.search-this-face-btn').forEach(btn => {
      btn.addEventListener('click', (e) => {
        e.stopPropagation();
        const faceId = parseInt(btn.dataset.faceId, 10);
        executeFaceSearch({ face_id: faceId });
      });
    });
  }

  function renderInspectorTags(tags, photoId) {
    elements.inspTagChips.innerHTML = '';
    if (!tags || !tags.length) {
      elements.inspTagChips.innerHTML = '<span class="empty-state-sm">No tags added yet</span>';
      return;
    }
    tags.forEach(t => {
      const chip = document.createElement('span');
      chip.className = 'tag-chip';
      chip.innerHTML = `<span>#${escapeHtml(t)}</span><span class="tag-chip-remove" title="Remove tag">&times;</span>`;
      chip.querySelector('.tag-chip-remove').addEventListener('click', async () => {
        const remaining = tags.filter(x => x !== t);
        await api(`/api/photos/${photoId}/tags`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ tags: remaining }),
        });
        await loadTags();
        renderInspectorTags(remaining, photoId);
      });
      elements.inspTagChips.appendChild(chip);
    });
  }

  // Stale request race controller
  let searchAbortController = null;

  function showSearchLoading(title, subtitle) {
    let elapsedSec = 0;
    elements.photoGrid.innerHTML = `
      <div class="search-loading-container">
        <div class="mac-spinner-lg"></div>
        <h3 class="search-loading-title">${escapeHtml(title)}</h3>
        <p class="search-loading-subtitle">${escapeHtml(subtitle)}</p>
        <span class="search-loading-timer" id="searchLoadingTimer">Elapsed: 0s</span>
      </div>
    `;
    const timerInterval = setInterval(() => {
      elapsedSec++;
      const timerEl = document.getElementById('searchLoadingTimer');
      if (timerEl) {
        if (elapsedSec >= 4) {
          timerEl.innerHTML = `Elapsed: ${elapsedSec}s &bull; <span style="opacity:0.85">Initializing neural model weights on cold-start (~10-15s)...</span>`;
        } else {
          timerEl.textContent = `Elapsed: ${elapsedSec}s`;
        }
      } else {
        clearInterval(timerInterval);
      }
    }, 1000);

    return () => clearInterval(timerInterval);
  }

  // --- Search Handlers ---
  async function executeSemanticSearch(query) {
    if (!query.trim()) return;
    if (searchAbortController) searchAbortController.abort();
    searchAbortController = new AbortController();

    if (elements.galleryEmptyState) elements.galleryEmptyState.style.display =  'none';
    const stopLoading = showSearchLoading(
      `Searching with Jina CLIP v2: "${query.trim()}"`,
      'Comparing 1024-dimensional semantic text vectors across 24,027 photos...'
    );

    try {
      const res = await fetch('/api/search/semantic', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ query: query.trim(), k: 100 }),
        signal: searchAbortController.signal,
      });
      if (!res.ok) {
        let msg = `HTTP ${res.status}`;
        try {
          const err = await readJsonResponse(res);
          msg = err.detail || msg;
        } catch (_) {
          try {
            const txt = await res.text();
            if (txt) msg = txt;
          } catch (_) {}
        }
        throw new Error(msg);
      }
      const data = await readJsonResponse(res);

      state.totalCount = data.count;
      state.totalPages = 1;
      if (elements.paginationBar) elements.paginationBar.style.display =  'none';

      elements.viewTitle.textContent = `Semantic: "${query}"`;
      elements.viewSubtitle.textContent = `${data.count} AI vector matches`;
      if (elements.searchInfoBar) elements.searchInfoBar.style.display =  'flex';
      elements.searchInfoText.textContent = `Top matches for concept "${query}"`;

      renderPhotos(data.results);
    } catch (err) {
      if (err.name === 'AbortError') return; // Cancelled by newer search
      showEmptyState('Semantic Search Error', err.message);
    } finally {
      stopLoading();
    }
  }

  function renderPeoplePicker() {
    ['peopleFacePicker', 'hybridPeopleFacePicker'].forEach(id => {
      const picker = document.getElementById(id);
      if (!picker) return;
      picker.replaceChildren();
      state.referenceFaces.forEach((face, index) => {
        const label = document.createElement('label');
        label.className = 'people-face-option';
        const checkbox = document.createElement('input');
        checkbox.type = 'checkbox';
        checkbox.checked = state.selectedFaceIds.has(face.face_id);
        checkbox.disabled = !checkbox.checked && state.selectedFaceIds.size >= 8;
        checkbox.addEventListener('change', () => {
          if (checkbox.checked) state.selectedFaceIds.add(face.face_id);
          else state.selectedFaceIds.delete(face.face_id);
          renderPeoplePicker();
        });
        label.append(checkbox);
        if (face.bbox && face.width && face.height && face.thumb_url) {
          const [left, top, right, bottom] = face.bbox;
          const side = Math.max(right - left, bottom - top) * 1.3;
          if (side > 0) {
            const crop = document.createElement('span');
            crop.className = 'people-face-crop';
            crop.style.backgroundImage = `url("${face.thumb_url.replaceAll('"', '%22')}")`;
            crop.style.backgroundSize = `${face.width * 40 / side}px ${face.height * 40 / side}px`;
            crop.style.backgroundPosition = `${-((left + right - side) / 2) * 40 / side}px ${-((top + bottom - side) / 2) * 40 / side}px`;
            label.append(crop);
          }
        }
        label.append(document.createTextNode(`Face ${index + 1}`));
        picker.append(label);
      });
    });
    const count = state.selectedFaceIds.size;
    const summary = document.getElementById('peopleSelectionSummary');
    if (summary) {
      summary.replaceChildren(document.createTextNode(count ? `${count} selected · all must appear in the same photo. ` : 'Select faces above. Selections stay when you open another photo.'));
      if (count) {
        const clear = document.createElement('button');
        clear.className = 'mac-btn sm';
        clear.textContent = 'Clear people';
        clear.addEventListener('click', () => { state.selectedFaceIds.clear(); renderPeoplePicker(); });
        summary.append(clear);
      }
    }
    if (elements.searchSelectedFaceBtn) {
      elements.searchSelectedFaceBtn.disabled = !count;
      elements.searchSelectedFaceBtn.style.display = 'inline-flex';
    }
  }

  async function executePeopleSearch(page = 1, query = '', ocrQuery = '') {
    if (!state.selectedFaceIds.size) return;
    const request = { face_ids: [...state.selectedFaceIds], page, page_size: state.pageSize, query, ocr_query: ocrQuery };
    if (searchAbortController) searchAbortController.abort();
    searchAbortController = new AbortController();
    const stopLoading = showSearchLoading('Finding selected people', 'Checking indexed faces across your library…');
    try {
      const response = await fetch('/api/people/search', { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(request), signal: searchAbortController.signal });
      const data = await readJsonResponse(response);
      if (!response.ok) throw new Error(data.detail || 'People search failed');

      let results = data.results || [];
      let total = data.total;
      let ocrNote = '';

      if (ocrQuery) ocrNote = ` · Indexed visible text: "${ocrQuery}" · unindexed photos excluded`;

      state.peopleQuery = query;
      state.peopleOcrQuery = ocrQuery;
      state.page = data.page;
      state.totalCount = total;
      state.totalPages = Math.max(1, Math.ceil(total / state.pageSize));
      renderPhotos(results);
      updateToolbarStats();
      elements.paginationBar.style.display = 'flex';
      elements.searchInfoBar.style.display = 'flex';
      elements.searchInfoText.textContent = `${total} qualifying photos · ${request.face_ids.length} selected people · automated matches need review${query ? ' · scene applies to whole photo' : ''}${ocrNote}`;
      elements.viewSubtitle.textContent = `${total} photos`;
    } catch (error) {
      if (error.name !== 'AbortError') showEmptyState('People search unavailable', error.message);
    } finally { stopLoading(); }
  }
  window.searchSelectedPeople = executePeopleSearch;

  let ocrBatchRun = null;
  async function postOcrBatch(path, payload) {
    const response = await fetch(`/api/scene-evidence/${path}`, {
      method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(payload)
    });
    const data = await readJsonResponse(response);
    if (!response.ok) throw new Error(data.detail || `Text indexing failed (${response.status})`);
    return data;
  }

  async function indexSelectedPeopleText() {
    const progress = document.getElementById('selectedTextProgress');
    const start = document.getElementById('indexSelectedTextBtn');
    const stop = document.getElementById('cancelSelectedTextBtn');
    const faceIds = [...state.selectedFaceIds];
    if (!faceIds.length) { progress.textContent = 'Select at least one face first.'; return; }
    if (ocrBatchRun) return;
    const run = {cancelled: false, ids: [], faceIds};
    ocrBatchRun = run;
    start.disabled = true;
    stop.style.display = 'inline-flex';
    let offset = 0;
    try {
      while (!run.cancelled) {
        const batch = await postOcrBatch('batch', {face_ids: faceIds, offset, limit: 25});
        run.ids = batch.jobs.map(job => job.id);
        if (batch.next_offset === offset && !batch.queue_full) break;
        if (batch.next_offset === offset && batch.queue_full) throw new Error('OCR queue is busy. Try again shortly.');
        while (!run.cancelled && run.ids.length) {
          const status = await postOcrBatch('batch/status', {job_ids: run.ids});
          const done = status.jobs.filter(job => ['completed', 'failed', 'cancelled', 'unavailable'].includes(job.state)).length;
          progress.textContent = `Checking visible text: ${offset + done} / ${batch.total} photos`;
          if (done === run.ids.length) break;
          await new Promise(resolve => setTimeout(resolve, 2000));
        }
        if (run.cancelled) break;
        offset = batch.next_offset;
        if (batch.complete) break;
      }
      progress.textContent = run.cancelled ? 'Text indexing stopped.' : `Text indexing finished for ${offset} photos. Search again to refresh matches.`;
    } catch (error) {
      progress.textContent = error.message || 'Text indexing stopped unexpectedly.';
    } finally {
      if (run.cancelled && run.ids.length) {
        try { await postOcrBatch('batch/cancel', {job_ids: run.ids}); } catch (_) { /* queued work may have finished */ }
      }
      if (ocrBatchRun === run) ocrBatchRun = null;
      start.disabled = false;
      stop.style.display = 'none';
    }
  }

  document.getElementById('indexSelectedTextBtn')?.addEventListener('click', indexSelectedPeopleText);
  document.getElementById('cancelSelectedTextBtn')?.addEventListener('click', () => {
    if (ocrBatchRun) ocrBatchRun.cancelled = true;
  });

  async function executeFaceSearch(params) {
    if (params.face_id) {
      state.selectedFaceIds = new Set([params.face_id]);
      renderPeoplePicker();
      return executePeopleSearch();
    }
    if (searchAbortController) searchAbortController.abort();
    searchAbortController = new AbortController();

    if (elements.galleryEmptyState) elements.galleryEmptyState.style.display =  'none';
    const stopLoading = showSearchLoading(
      'Searching Face Identity',
      'Comparing 512-dimensional facial recognition vectors across 209,159 detected faces...'
    );

    try {
      const res = await fetch('/api/search/face', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...params, k: 100 }),
        signal: searchAbortController.signal,
      });
      if (!res.ok) {
        let msg = `HTTP ${res.status}`;
        try {
          const err = await readJsonResponse(res);
          msg = err.detail || msg;
        } catch (_) {
          try {
            const txt = await res.text();
            if (txt) msg = txt;
          } catch (_) {}
        }
        throw new Error(msg);
      }
      const data = await readJsonResponse(res);

      state.totalCount = data.count;
      state.totalPages = 1;
      if (elements.paginationBar) elements.paginationBar.style.display =  'none';

      elements.viewTitle.textContent = 'Face Search Matches';
      elements.viewSubtitle.textContent = `${data.count} photos found`;
      if (elements.searchInfoBar) elements.searchInfoBar.style.display =  'flex';
      elements.searchInfoText.textContent = `Found ${data.count} photos containing this face identity`;

      renderPhotos(data.results);
    } catch (err) {
      if (err.name === 'AbortError') return;
      showEmptyState('Face Search Error', err.message);
    } finally {
      stopLoading();
    }
  }

  async function executeHybridSearch(query, beta) {
    if (!query.trim()) {
      alert('Please enter a semantic text prompt for hybrid search.');
      return;
    }

    if (searchAbortController) searchAbortController.abort();
    searchAbortController = new AbortController();

    if (elements.galleryEmptyState) elements.galleryEmptyState.style.display =  'none';

    if (state.hybridTargetMode === 'upload') {
      if (!state.hybridUploadedFile) {
        alert('Please upload a targeted photo for face identity, or switch to "Select From Library".');
        return;
      }

      const stopLoading = showSearchLoading(
        'Running Hybrid Search (Text + Uploaded Target Face)',
        `Extracting target face and fusing with text concept "${query}" (β=${beta})...`
      );

      const formData = new FormData();
      formData.append('file', state.hybridUploadedFile);
      formData.append('query', query.trim());
      formData.append('beta', String(beta));
      formData.append('k', '100');

      try {
        const res = await fetch('/api/search/hybrid-upload', {
          method: 'POST',
          body: formData,
          signal: searchAbortController.signal,
        });
        if (!res.ok) {
          let msg = `HTTP ${res.status}`;
          try {
            const err = await readJsonResponse(res);
            msg = err.detail || msg;
          } catch (_) {
            try {
              const txt = await res.text();
              if (txt) msg = txt;
            } catch (_) {}
          }
          throw new Error(msg);
        }
        const data = await readJsonResponse(res);

        state.totalCount = data.count;
        state.totalPages = 1;
        if (elements.paginationBar) elements.paginationBar.style.display =  'none';

        elements.viewTitle.textContent = `Hybrid: "${query}" + Uploaded Target`;
        elements.viewSubtitle.textContent = `${data.count} balanced matches (β=${beta})`;
        if (elements.searchInfoBar) elements.searchInfoBar.style.display =  'flex';
        elements.searchInfoText.textContent = `Hybrid results: "${query}" + Uploaded Target (${escapeHtml(state.hybridUploadedFile.name)}, β=${beta})`;

        renderPhotos(data.results);
      } catch (err) {
        if (err.name === 'AbortError') return;
        showEmptyState('Hybrid Search Error', err.message);
      } finally {
        stopLoading();
      }
    } else {
      // Library face selection mode
      if (!state.hybridSelectedFace) {
        alert('Please select a target face from the library first.');
        return;
      }

      const stopLoading = showSearchLoading(
        'Running Hybrid Search (Text + Library Face)',
        `Fusing text concept "${query}" with selected face identity across 24,027 photos (β=${beta})...`
      );

      try {
        const res = await fetch('/api/search/hybrid', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            query: query.trim(),
            face_id: state.hybridSelectedFace.face_id,
            beta: parseFloat(beta),
            k: 100,
          }),
          signal: searchAbortController.signal,
        });
        if (!res.ok) {
          let msg = `HTTP ${res.status}`;
          try {
            const err = await readJsonResponse(res);
            msg = err.detail || msg;
          } catch (_) {
            try {
              const txt = await res.text();
              if (txt) msg = txt;
            } catch (_) {}
          }
          throw new Error(msg);
        }
        const data = await readJsonResponse(res);

        state.totalCount = data.count;
        state.totalPages = 1;
        if (elements.paginationBar) elements.paginationBar.style.display =  'none';

        elements.viewTitle.textContent = `Hybrid: "${query}" + Face`;
        elements.viewSubtitle.textContent = `${data.count} balanced matches (β=${beta})`;
        if (elements.searchInfoBar) elements.searchInfoBar.style.display =  'flex';
        elements.searchInfoText.textContent = `Hybrid results: Text + Target Face (S_final = S_sem + ${beta} * S_face)`;

        renderPhotos(data.results);
      } catch (err) {
        if (err.name === 'AbortError') return;
        showEmptyState('Hybrid Search Error', err.message);
      } finally {
        stopLoading();
      }
    }
  }

  // --- Indexing Manager ---
  async function pollIndexingProgress() {
    try {
      const job = await api('/api/indexing/progress');
      elements.indexingStageBadge.className = `status-badge ${job.stage}`;
      elements.indexingStageBadge.textContent = job.stage;

      elements.indexProgressCount.textContent = `${job.current.toLocaleString()} / ${job.total.toLocaleString()}`;
      elements.indexSpeed.textContent = `${job.speed_ips} img/s`;
      elements.indexTimePerImg.textContent = `${job.time_per_image} s`;
      elements.indexEta.textContent = `${job.elapsed}s / ${job.eta}s`;

      const pct = job.total > 0 ? (job.current / job.total) * 100 : 0;
      elements.indexProgressBar.style.width = `${pct}%`;

      // Update 48 node cells
      if (job.node_states && job.node_states.length === 48) {
        job.node_states.forEach((stateCode, i) => {
          const cell = document.getElementById(`node-cell-${i}`);
          if (cell) {
            cell.className = 'node-cell ' + (stateCode === 2 ? 'completed' : stateCode === 1 ? 'active' : 'pending');
          }
        });
      }

      if (job.active) {
        if (elements.startIndexingBtn) elements.startIndexingBtn.style.display =  'none';
        if (elements.cancelIndexingBtn) elements.cancelIndexingBtn.style.display =  'inline-flex';
        document.getElementById('indexingSidebarIndicator').style.display = 'block';
      } else {
        if (elements.startIndexingBtn) elements.startIndexingBtn.style.display =  'inline-flex';
        if (elements.cancelIndexingBtn) elements.cancelIndexingBtn.style.display =  'none';
        document.getElementById('indexingSidebarIndicator').style.display = 'none';
        if (state.indexingTimer) {
          clearInterval(state.indexingTimer);
          state.indexingTimer = null;
        }
      }
    } catch (err) {
      console.error('Indexing poll error:', err);
    }
  }

  // --- Diagnostics Panel ---
  async function loadDiagnostics() {
    elements.diagnosticsTbody.innerHTML = '<tr><td colspan="2" class="loading-cell">Querying hardware and models...</td></tr>';
    try {
      const data = await api('/api/status');
      let html = '';
      for (const [k, v] of Object.entries(data.diagnostics)) {
        html += `<tr><td><strong>${escapeHtml(k)}</strong></td><td>${escapeHtml(String(v))}</td></tr>`;
      }
      elements.diagnosticsTbody.innerHTML = html;
    } catch (err) {
      elements.diagnosticsTbody.innerHTML = `<tr><td colspan="2" class="error-cell">Error: ${escapeHtml(err.message)}</td></tr>`;
    }
  }

  // --- Slideshow & Photo Viewer Controller ---
  function fitSlideshowImage() {
    if (!elements.slideshowImg || !elements.slideshowImg.naturalWidth) return;
    const stage = document.querySelector('.slideshow-stage');
    if (!stage) return;
    const padX = window.innerWidth <= 800 ? 90 : 200;
    const padY = window.innerHeight <= 600 ? 30 : 60;
    const availW = Math.max(100, stage.clientWidth - padX);
    const availH = Math.max(100, stage.clientHeight - padY);
    const nw = elements.slideshowImg.naturalWidth;
    const nh = elements.slideshowImg.naturalHeight;
    const ratio = nw / nh;
    let targetW = availW;
    let targetH = targetW / ratio;
    if (targetH > availH) {
      targetH = availH;
      targetW = targetH * ratio;
    }
    elements.slideshowImg.style.width = `${Math.round(targetW)}px`;
    elements.slideshowImg.style.height = `${Math.round(targetH)}px`;
  }

  window.addEventListener('resize', () => {
    if (state.slideshow.active) fitSlideshowImage();
  });

  function openSlideshow(startIndex = 0) {
    if (!state.currentItems || !state.currentItems.length) {
      return;
    }
    state.slideshow.active = true;
    state.slideshow.currentIndex = Math.max(0, Math.min(startIndex, state.currentItems.length - 1));
    if (elements.slideshowOverlay) elements.slideshowOverlay.style.display =  'flex';
    renderSlideshowFilmstrip();
    updateSlideView();
    startSlideshow();
  }

  function closeSlideshow() {
    state.slideshow.active = false;
    pauseSlideshow();
    if (elements.slideshowOverlay) elements.slideshowOverlay.style.display =  'none';
    if (document.fullscreenElement) {
      document.exitFullscreen().catch(() => {});
    }
  }

  function updateSlideView() {
    if (!state.currentItems.length) return;
    const item = state.currentItems[state.slideshow.currentIndex];
    if (!item) return;

    elements.slideshowCounter.textContent = `${state.slideshow.currentIndex + 1} of ${state.currentItems.length}`;
    elements.slideshowFilename.textContent = item.filename;

    if (item.score !== undefined) {
      if (elements.slideshowScoreBadge) elements.slideshowScoreBadge.style.display =  'inline-block';
      elements.slideshowScoreBadge.textContent = `${(item.score * 100).toFixed(1)}% match`;
    } else if (item.total_score !== undefined) {
      if (elements.slideshowScoreBadge) elements.slideshowScoreBadge.style.display =  'inline-block';
      elements.slideshowScoreBadge.textContent = `Match: ${item.total_score.toFixed(2)}`;
    } else {
      if (elements.slideshowScoreBadge) elements.slideshowScoreBadge.style.display =  'none';
    }

    elements.slideshowImg.onload = () => {
      fitSlideshowImage();
    };
    elements.slideshowImg.src = `/api/photos/${item.id}/file`;
    elements.slideshowImg.onerror = () => {
      elements.slideshowImg.src = item.thumb_url || `/api/photos/${item.id}/thumbnail`;
    };
    if (elements.slideshowImg.complete && elements.slideshowImg.naturalWidth) {
      fitSlideshowImage();
    }

    // Update active thumbnail in filmstrip
    document.querySelectorAll('.filmstrip-thumb-wrap').forEach((el, idx) => {
      if (idx === state.slideshow.currentIndex) {
        el.classList.add('active');
        el.scrollIntoView({ behavior: 'smooth', block: 'nearest', inline: 'center' });
      } else {
        el.classList.remove('active');
      }
    });

    // Reset progress line animation
    if (elements.slideshowProgressLine) {
      elements.slideshowProgressLine.style.transition = 'none';
      elements.slideshowProgressLine.style.width = '0%';
      if (state.slideshow.isPlaying) {
        setTimeout(() => {
          if (state.slideshow.isPlaying) {
            elements.slideshowProgressLine.style.transition = `width ${state.slideshow.intervalDuration}ms linear`;
            elements.slideshowProgressLine.style.width = '100%';
          }
        }, 30);
      }
    }
  }

  function nextSlide() {
    if (!state.currentItems.length) return;
    state.slideshow.currentIndex = (state.slideshow.currentIndex + 1) % state.currentItems.length;
    updateSlideView();
  }

  function prevSlide() {
    if (!state.currentItems.length) return;
    state.slideshow.currentIndex = (state.slideshow.currentIndex - 1 + state.currentItems.length) % state.currentItems.length;
    updateSlideView();
  }

  function toggleSlideshowPlay() {
    if (state.slideshow.isPlaying) {
      pauseSlideshow();
    } else {
      startSlideshow();
    }
  }

  function startSlideshow() {
    state.slideshow.isPlaying = true;
    if (elements.slideshowPlayPauseBtn) {
      elements.slideshowPlayPauseBtn.title = 'Pause Slideshow (Space)';
    }
    if (elements.slideshowPlayIcon) if (elements.slideshowPlayIcon) elements.slideshowPlayIcon.style.display =  'none';
    if (elements.slideshowPauseIcon) if (elements.slideshowPauseIcon) elements.slideshowPauseIcon.style.display =  'block';
    if (elements.slideshowPlayText) elements.slideshowPlayText.textContent = 'Pause';

    if (state.slideshow.intervalId) clearInterval(state.slideshow.intervalId);
    state.slideshow.intervalId = setInterval(() => {
      nextSlide();
    }, state.slideshow.intervalDuration);

    if (elements.slideshowProgressLine) {
      elements.slideshowProgressLine.style.transition = `width ${state.slideshow.intervalDuration}ms linear`;
      elements.slideshowProgressLine.style.width = '100%';
    }
  }

  function pauseSlideshow() {
    state.slideshow.isPlaying = false;
    if (elements.slideshowPlayPauseBtn) {
      elements.slideshowPlayPauseBtn.title = 'Play Slideshow (Space)';
    }
    if (elements.slideshowPlayIcon) if (elements.slideshowPlayIcon) elements.slideshowPlayIcon.style.display =  'block';
    if (elements.slideshowPauseIcon) if (elements.slideshowPauseIcon) elements.slideshowPauseIcon.style.display =  'none';
    if (elements.slideshowPlayText) elements.slideshowPlayText.textContent = 'Play';

    if (state.slideshow.intervalId) {
      clearInterval(state.slideshow.intervalId);
      state.slideshow.intervalId = null;
    }
    if (elements.slideshowProgressLine) {
      elements.slideshowProgressLine.style.transition = 'none';
      elements.slideshowProgressLine.style.width = '0%';
    }
  }

  function setSlideshowSpeed(durationMs, activeBtn) {
    state.slideshow.intervalDuration = durationMs;
    document.querySelectorAll('.speed-btn').forEach(b => b.classList.remove('active'));
    if (activeBtn) activeBtn.classList.add('active');
    if (state.slideshow.isPlaying) {
      startSlideshow();
    }
  }

  function renderSlideshowFilmstrip() {
    if (!elements.slideshowFilmstrip) return;
    elements.slideshowFilmstrip.innerHTML = '';
    const frag = document.createDocumentFragment();
    state.currentItems.forEach((photo, idx) => {
      const wrap = document.createElement('div');
      wrap.className = `filmstrip-thumb-wrap ${idx === state.slideshow.currentIndex ? 'active' : ''}`;
      wrap.innerHTML = `<img class="filmstrip-thumb" src="${photo.thumb_url || '/api/photos/' + photo.id + '/thumbnail'}" alt="${escapeHtml(photo.filename)}" loading="lazy">`;
      wrap.addEventListener('click', (e) => {
        e.stopPropagation();
        state.slideshow.currentIndex = idx;
        updateSlideView();
        if (state.slideshow.isPlaying) {
          startSlideshow();
        }
      });
      frag.appendChild(wrap);
    });
    elements.slideshowFilmstrip.appendChild(frag);
  }

  function toggleFullscreen() {
    if (!document.fullscreenElement) {
      if (elements.slideshowOverlay.requestFullscreen) {
        elements.slideshowOverlay.requestFullscreen().catch(() => {});
      }
    } else {
      if (document.exitFullscreen) {
        document.exitFullscreen().catch(() => {});
      }
    }
  }

  function openLightbox(photoId, filename) {
    const idx = state.currentItems.findIndex(p => p.id === photoId);
    if (idx !== -1) {
      openSlideshow(idx);
    } else {
      state.currentItems = [{ id: photoId, filename: filename, thumb_url: `/api/photos/${photoId}/thumbnail` }];
      openSlideshow(0);
    }
  }

  // ==============================================================================
  // INTERACTIVE SCENE EXPLORER CONTROLLER
  // ==============================================================================
  const sceneState = {
    activePhotoId: null,
    activePhotoFilename: '',
    analysisData: null,
    showMasks: true,
    showLabels: false,
    showConf: false,
    selectedSubject: null,
    pollingTimer: null,
    resizeObserver: null,
    relatedResults: [],
    focusedResultIndex: -1,
  };

  function updateHUDStep(step) {
    const steps = ['loading', 'detecting', 'mapping', 'ready'];
    const targetIdx = steps.indexOf(step);
    if (!elements.sceneProgressTracker) return;
    const stepEls = elements.sceneProgressTracker.querySelectorAll('.hud-step');
    stepEls.forEach((el, idx) => {
      el.classList.remove('active', 'done');
      if (idx < targetIdx) {
        el.classList.add('done');
      } else if (idx === targetIdx) {
        el.classList.add('active');
      }
    });

    if (elements.sceneStatusDot) {
      elements.sceneStatusDot.className = 'hud-status-indicator ' + (step === 'ready' ? 'ready' : (step === 'error' ? 'error' : 'analyzing'));
    }
  }

  function setHUDStatusText(text) {
    if (elements.sceneStatusText) {
      elements.sceneStatusText.textContent = text;
    }
  }

  function alignSceneSvgOverlay() {
    if (!elements.sceneImg || !elements.sceneSvgOverlay || !elements.sceneCanvasContainer) return;
    const img = elements.sceneImg;
    const container = elements.sceneCanvasContainer;

    if (!img.naturalWidth || !img.naturalHeight) return;
    const naturalW = img.naturalWidth;
    const naturalH = img.naturalHeight;
    const containerW = container.clientWidth;
    const containerH = container.clientHeight;

    if (containerW === 0 || containerH === 0) return;

    const imgRatio = naturalW / naturalH;
    const containerRatio = containerW / containerH;

    let renderedW, renderedH, offsetX, offsetY;
    if (containerRatio > imgRatio) {
      renderedH = containerH;
      renderedW = containerH * imgRatio;
      offsetX = (containerW - renderedW) / 2;
      offsetY = 0;
    } else {
      renderedW = containerW;
      renderedH = containerW / imgRatio;
      offsetX = 0;
      offsetY = (containerH - renderedH) / 2;
    }

    // Give the image the same fitted dimensions used by the overlay. A
    // max-width alone leaves cached thumbnails at their small natural size.
    img.style.width = `${renderedW}px`;
    img.style.height = `${renderedH}px`;
    elements.sceneSvgOverlay.style.position = 'absolute';
    elements.sceneSvgOverlay.style.left = `${Math.round(offsetX)}px`;
    elements.sceneSvgOverlay.style.top = `${Math.round(offsetY)}px`;
    elements.sceneSvgOverlay.style.width = `${Math.round(renderedW)}px`;
    elements.sceneSvgOverlay.style.height = `${Math.round(renderedH)}px`;
    elements.sceneSvgOverlay.setAttribute('viewBox', '0 0 1000 1000');
    // The coordinate system is normalized independently on X and Y. Without
    // this, SVG's default "meet" behavior letterboxes the square viewBox and
    // shifts every face horizontally on landscape photographs.
    elements.sceneSvgOverlay.setAttribute('preserveAspectRatio', 'none');
  }

  async function openSceneExplorer(photoId, forceRetry = false) {
    if (!photoId) return;
    sceneState.activePhotoId = photoId;
    sceneState.selectedSubject = null;
    sceneState.focusedResultIndex = -1;
    if (sceneState.pollingTimer) {
      clearInterval(sceneState.pollingTimer);
      sceneState.pollingTimer = null;
    }

    const item = state.currentItems.find(p => p.id === photoId);
    sceneState.activePhotoFilename = item ? item.filename : `Photo #${photoId}`;

    if (elements.sceneExplorerModal) {
      elements.sceneExplorerModal.classList.add('open');
      elements.sceneExplorerModal.style.display = 'flex';
      elements.sceneExplorerModal.focus();
    }

    if (elements.sceneScanLine) {
      elements.sceneScanLine.classList.remove('animating');
      void elements.sceneScanLine.offsetWidth;
      elements.sceneScanLine.classList.add('animating');
    }

    if (elements.sceneRetryBtn) elements.sceneRetryBtn.style.display = 'none';
    if (elements.sceneStageError) elements.sceneStageError.style.display = 'none';
    if (elements.sceneStageLoader) elements.sceneStageLoader.style.display = 'flex';
    if (elements.sceneSvgOverlay) elements.sceneSvgOverlay.innerHTML = '';
    if (elements.railResultsList) elements.railResultsList.innerHTML = '';
    if (elements.sheetResultsList) elements.sheetResultsList.innerHTML = '';
    if (elements.railMatchCount) elements.railMatchCount.textContent = '0 matches';
    if (elements.sheetMatchCount) elements.sheetMatchCount.textContent = '0 matches';
    if (elements.railSubjectTitle) elements.railSubjectTitle.textContent = 'Select Subject';
    if (elements.sheetSubjectTitle) elements.sheetSubjectTitle.textContent = 'Select Subject';

    if (elements.sceneFilenameHUD) elements.sceneFilenameHUD.textContent = sceneState.activePhotoFilename;
    if (elements.sceneDimsHUD) elements.sceneDimsHUD.textContent = 'Loading…';
    if (elements.sceneSubjectsCountHUD) elements.sceneSubjectsCountHUD.textContent = '0 Subjects';
    if (elements.sceneQualityHUD) elements.sceneQualityHUD.textContent = 'Source: --';

    updateHUDStep('loading');
    setHUDStatusText('LOADING ASSETS...');

    if (elements.sceneImg) {
      elements.sceneImg.style.width = '';
      elements.sceneImg.style.height = '';
      elements.sceneImg.onload = () => {
        alignSceneSvgOverlay();
      };
      elements.sceneImg.onerror = () => {
        const fallback = `/api/photos/${photoId}/thumbnail`;
        if (!elements.sceneImg.src.endsWith(fallback)) elements.sceneImg.src = fallback;
      };
      elements.sceneImg.src = `/api/photos/${photoId}/file`;
    }

    if (!sceneState.resizeObserver && elements.sceneCanvasContainer) {
      sceneState.resizeObserver = new ResizeObserver(() => {
        alignSceneSvgOverlay();
      });
      sceneState.resizeObserver.observe(elements.sceneCanvasContainer);
    }

    try {
      updateHUDStep('detecting');
      setHUDStatusText('LOCATING INDEXED FACES...');
      const detail = await api(`/api/photos/${photoId}`);
      const imageW = Number(detail.width) || 1;
      const imageH = Number(detail.height) || 1;
      const faceOverlays = (detail.faces || []).map(face => {
        const raw = face.bbox || [0, 0, 0, 0];
        const boxW = Math.max(0, raw[2] - raw[0]);
        const boxH = Math.max(0, raw[3] - raw[1]);
        // InsightFace boxes include a little head/background context. Tighten
        // them uniformly while keeping the face centre unchanged.
        const px = boxW * 0.08;
        const pyTop = boxH * 0.08;
        const pyBottom = boxH * 0.06;
        return {
          face_id: face.face_id,
          face_no: face.face_no,
          confidence: face.det_score,
          linked_person_object_id: face.face_id,
          bbox: [
            Math.max(0, (raw[0] + px) / imageW),
            Math.max(0, (raw[1] + pyTop) / imageH),
            Math.min(1, (raw[2] - px) / imageW),
            Math.min(1, (raw[3] - pyBottom) / imageH),
          ],
        };
      });
      updateHUDStep('mapping');
      onAnalysisComplete({
        photo_id: photoId,
        status: 'complete',
        source_quality: detail.file_exists ? 'original' : 'thumbnail',
        image_width: imageW,
        image_height: imageH,
        object_overlays: [],
        face_overlays: faceOverlays,
      });
    } catch (err) {
      onAnalysisError(err.message || 'Failed to load face positions.');
    }
  }

  function onAnalysisComplete(data) {
    sceneState.analysisData = data;
    if (elements.sceneStageLoader) elements.sceneStageLoader.style.display = 'none';
    if (elements.sceneStageError) elements.sceneStageError.style.display = 'none';

    updateHUDStep('ready');
    setHUDStatusText('SCENE READY // CLICK SUBJECT');

    const w = data.image_width || elements.sceneImg.naturalWidth || 0;
    const h = data.image_height || elements.sceneImg.naturalHeight || 0;
    if (elements.sceneDimsHUD) elements.sceneDimsHUD.textContent = `${w} × ${h}`;
    const faceCount = getDisplayFaces(data.face_overlays || []).length;
    if (elements.sceneSubjectsCountHUD) {
      elements.sceneSubjectsCountHUD.textContent = `${faceCount} Face${faceCount === 1 ? '' : 's'}`;
    }
    if (elements.sceneQualityHUD) {
      const q = data.source_quality === 'original' ? 'Original' : 'Cached Thumbnail';
      elements.sceneQualityHUD.textContent = `Source: ${q}`;
    }

    alignSceneSvgOverlay();
    renderSceneOverlays(data);
  }

  function getDisplayFaces(faces) {
    if (!faces.length) return [];
    const areas = faces
      .map(face => Math.max(0, face.bbox[2] - face.bbox[0]) * Math.max(0, face.bbox[3] - face.bbox[1]))
      .filter(area => area > 0)
      .sort((a, b) => a - b);
    const medianArea = areas.length ? areas[Math.floor(areas.length / 2)] : 0;
    const maxTypicalArea = medianArea > 0 ? medianArea * 3.5 : 1;
    return faces.filter(face => {
      const area = Math.max(0, face.bbox[2] - face.bbox[0]) * Math.max(0, face.bbox[3] - face.bbox[1]);
      return face.linked_person_object_id != null && area > 0 && area <= maxTypicalArea;
    });
  }

  function onAnalysisError(msg) {
    if (elements.sceneStageLoader) elements.sceneStageLoader.style.display = 'none';
    if (elements.sceneStageError) {
      elements.sceneStageError.style.display = 'block';
      if (elements.sceneErrorDetail) elements.sceneErrorDetail.textContent = msg;
    }
    if (elements.sceneRetryBtn) elements.sceneRetryBtn.style.display = 'inline-flex';
    updateHUDStep('error');
    setHUDStatusText('ANALYSIS ERROR');
  }

  function closeSceneExplorer() {
    if (elements.sceneExplorerModal) {
      elements.sceneExplorerModal.classList.remove('open');
      elements.sceneExplorerModal.style.display = 'none';
    }
    if (sceneState.pollingTimer) {
      clearInterval(sceneState.pollingTimer);
      sceneState.pollingTimer = null;
    }
    sceneState.activePhotoId = null;
    sceneState.analysisData = null;
    sceneState.selectedSubject = null;
  }

  function renderSceneOverlays(data) {
    const svg = elements.sceneSvgOverlay;
    if (!svg) return;
    svg.innerHTML = '';

    // People are selected using their precise face boxes. Full-body person
    // polygons obscure group photos and make it unclear which face is active.
    // Keep segmentation masks only for non-person objects.
    const objects = (data.object_overlays || []).filter(obj => obj.label !== 'person');
    const faces = sceneState.showMasks ? getDisplayFaces(data.face_overlays || []) : [];

    const ns = 'http://www.w3.org/2000/svg';

    if (sceneState.showMasks) {
      objects.forEach((obj, idx) => {
        const group = document.createElementNS(ns, 'g');
        group.setAttribute('class', 'scene-subject-group scene-object-group');
        group.setAttribute('data-type', 'object');
        group.setAttribute('data-id', String(obj.object_id));
        group.setAttribute('data-label', String(obj.label));
        group.setAttribute('tabindex', '0');
        group.setAttribute('role', 'button');
        const pct = Math.round((obj.confidence || 0) * 100);
        group.setAttribute('aria-label', `${obj.label} ${pct}%`);

        const polyPts = (obj.polygon || []).map(pt => `${Math.round(pt[0] * 1000)},${Math.round(pt[1] * 1000)}`).join(' ');

        const glow = document.createElementNS(ns, 'polygon');
        glow.setAttribute('class', 'scene-polygon-glow');
        glow.setAttribute('points', polyPts);
        group.appendChild(glow);

        const poly = document.createElementNS(ns, 'polygon');
        poly.setAttribute('class', 'scene-polygon');
        poly.setAttribute('points', polyPts);
        group.appendChild(poly);

        if (sceneState.showLabels) {
          const bx1 = Math.round(obj.bbox[0] * 1000);
          const by1 = Math.round(obj.bbox[1] * 1000);

          const badgeG = document.createElementNS(ns, 'g');
          badgeG.setAttribute('class', 'scene-label-badge');

          const labelText = `#${idx + 1} ${obj.label.toUpperCase()}${sceneState.showConf ? ` ${pct}%` : ''}`;
          const badgeText = document.createElementNS(ns, 'text');
          badgeText.setAttribute('x', String(bx1 + 6));
          badgeText.setAttribute('y', String(Math.max(16, by1 - 6)));
          badgeText.textContent = labelText;

          const textW = labelText.length * 7.2 + 10;
          const badgeRect = document.createElementNS(ns, 'rect');
          badgeRect.setAttribute('x', String(bx1));
          badgeRect.setAttribute('y', String(Math.max(2, by1 - 20)));
          badgeRect.setAttribute('width', String(textW));
          badgeRect.setAttribute('height', '18');
          badgeRect.setAttribute('rx', '3');

          badgeG.appendChild(badgeRect);
          badgeG.appendChild(badgeText);
          group.appendChild(badgeG);
        }

        setupSubjectInteractions(group, 'object', obj.object_id, `#${idx + 1} ${obj.label.toUpperCase()}`);
        svg.appendChild(group);
      });
    }

    faces.forEach((face) => {
      const group = document.createElementNS(ns, 'g');
      group.setAttribute('class', 'scene-subject-group scene-face-group');
      group.setAttribute('data-type', 'face');
      group.setAttribute('data-id', String(face.face_id));
      group.setAttribute('tabindex', '0');
      group.setAttribute('role', 'button');
      const pct = Math.round((face.confidence || 0) * 100);
      const faceLabel = `Person ${face.face_no + 1}`;
      group.setAttribute('aria-label', `${faceLabel} ${pct}%`);

      const fx1 = face.bbox[0] * 1000;
      const fy1 = face.bbox[1] * 1000;
      const fx2 = face.bbox[2] * 1000;
      const fy2 = face.bbox[3] * 1000;

      const faceW = Math.max(8, fx2 - fx1);
      const faceH = Math.max(8, fy2 - fy1);
      const padX = Math.min(7, faceW * 0.08);
      const padY = Math.min(7, faceH * 0.06);
      const rx = Math.min(18, Math.max(5, faceW * 0.22));

      const ringGlow = document.createElementNS(ns, 'rect');
      ringGlow.setAttribute('class', 'scene-face-ring-glow');
      ringGlow.setAttribute('x', String(fx1 - padX));
      ringGlow.setAttribute('y', String(fy1 - padY));
      ringGlow.setAttribute('width', String(faceW + padX * 2));
      ringGlow.setAttribute('height', String(faceH + padY * 2));
      ringGlow.setAttribute('rx', String(rx));
      group.appendChild(ringGlow);

      const ring = document.createElementNS(ns, 'rect');
      ring.setAttribute('class', 'scene-face-ring');
      ring.setAttribute('x', String(fx1 - padX));
      ring.setAttribute('y', String(fy1 - padY));
      ring.setAttribute('width', String(faceW + padX * 2));
      ring.setAttribute('height', String(faceH + padY * 2));
      ring.setAttribute('rx', String(rx));
      group.appendChild(ring);

      if (sceneState.showLabels) {
        const badgeG = document.createElementNS(ns, 'g');
        badgeG.setAttribute('class', 'scene-face-badge');

        const labelText = `${faceLabel.toUpperCase()}${sceneState.showConf ? ` ${pct}%` : ''}`;
        const badgeText = document.createElementNS(ns, 'text');
        badgeText.setAttribute('x', String(Math.round(fx1 + 5)));
        badgeText.setAttribute('y', String(Math.max(16, Math.round(fy1 - 5))));
        badgeText.textContent = labelText;

        const textW = labelText.length * 7.2 + 10;
        const badgeRect = document.createElementNS(ns, 'rect');
        badgeRect.setAttribute('x', String(Math.round(fx1)));
        badgeRect.setAttribute('y', String(Math.max(2, Math.round(fy1 - 19))));
        badgeRect.setAttribute('width', String(textW));
        badgeRect.setAttribute('height', '18');
        badgeRect.setAttribute('rx', '3');

        badgeG.appendChild(badgeRect);
        badgeG.appendChild(badgeText);
        group.appendChild(badgeG);
      }

      setupSubjectInteractions(group, 'face', face.face_id, faceLabel);
      svg.appendChild(group);
    });
  }

  function setupSubjectInteractions(group, type, id, title) {
    const svg = elements.sceneSvgOverlay;

    const onEnter = () => {
      if (svg) svg.classList.add('dimmed-others');
      group.classList.add('highlighted');
    };
    const onLeave = () => {
      if (svg) svg.classList.remove('dimmed-others');
      group.classList.remove('highlighted');
    };

    group.addEventListener('mouseenter', onEnter);
    group.addEventListener('mouseleave', onLeave);
    group.addEventListener('focus', onEnter);
    group.addEventListener('blur', onLeave);

    const onActivate = (e) => {
      e.preventDefault();
      e.stopPropagation();
      performSubjectSearch(type, id, title);
    };

    group.addEventListener('click', onActivate);
    group.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' || e.key === ' ') {
        onActivate(e);
      }
    });
  }

  async function performSubjectSearch(subjectType, subjectId, title) {
    sceneState.selectedSubject = { type: subjectType, id: subjectId, title: title };

    if (elements.railSubjectTitle) elements.railSubjectTitle.textContent = title;
    if (elements.sheetSubjectTitle) elements.sheetSubjectTitle.textContent = title;
    if (elements.railLoading) elements.railLoading.style.display = 'flex';
    if (elements.railHint) elements.railHint.style.display = 'none';

    if (elements.sceneResultsSheet) {
      elements.sceneResultsSheet.classList.remove('collapsed');
    }

    try {
      const payload = {
        photo_id: sceneState.activePhotoId,
        subject_type: subjectType,
        subject_id: subjectId,
        k: 30,
      };

      const res = await api('/api/search/subject', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });

      renderSubjectResults(res.results || []);
    } catch (err) {
      const msg = `<div class="rail-hint">Search failed: ${escapeHtml(err.message)}</div>`;
      if (elements.railResultsList) elements.railResultsList.innerHTML = msg;
      if (elements.sheetResultsList) elements.sheetResultsList.innerHTML = msg;
    } finally {
      if (elements.railLoading) elements.railLoading.style.display = 'none';
    }
  }

  function renderSubjectResults(results) {
    sceneState.relatedResults = results || [];
    sceneState.focusedResultIndex = -1;

    const countText = `${results.length} match${results.length === 1 ? '' : 'es'}`;
    if (elements.railMatchCount) elements.railMatchCount.textContent = countText;
    if (elements.sheetMatchCount) elements.sheetMatchCount.textContent = countText;

    const railContainer = elements.railResultsList;
    const sheetContainer = elements.sheetResultsList;

    if (railContainer) railContainer.innerHTML = '';
    if (sheetContainer) sheetContainer.innerHTML = '';

    if (!results.length) {
      const emptyMsg = '<div class="rail-hint" style="grid-column:1/-1;">No matching photos found in library.</div>';
      if (railContainer) railContainer.innerHTML = emptyMsg;
      if (sheetContainer) sheetContainer.innerHTML = emptyMsg;
      return;
    }

    const createCard = (photo) => {
      const card = document.createElement('div');
      card.className = 'rail-card scene-result-card';
      card.dataset.id = photo.id;
      card.setAttribute('tabindex', '0');
      card.setAttribute('role', 'option');

      const pct = photo.score !== undefined ? `${Math.max(0, Math.min(100, Math.round(photo.score * 100)))}%` : '';

      card.innerHTML = `
        <div class="rail-card-thumb-wrap">
          <img class="rail-card-thumb" src="${photo.thumb_url}" loading="lazy" alt="${escapeHtml(photo.filename)}" onerror="this.src='/static/placeholder.svg'">
          ${pct ? `<span class="rail-score-badge">${pct}</span>` : ''}
        </div>
        <div class="rail-card-info">
          <div class="rail-card-filename" title="${escapeHtml(photo.filename)}">${escapeHtml(photo.filename)}</div>
          <button class="rail-analyze-btn" type="button">Analyze Scene</button>
        </div>
      `;

      const onSelect = () => {
        closeSceneExplorer();
        openLightbox(photo.id, photo.filename);
      };

      card.addEventListener('click', onSelect);
      card.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault();
          onSelect();
        }
      });

      const analyzeBtn = card.querySelector('.rail-analyze-btn');
      if (analyzeBtn) {
        analyzeBtn.addEventListener('click', (e) => {
          e.stopPropagation();
          openSceneExplorer(photo.id);
        });
      }

      return card;
    };

    results.forEach(photo => {
      if (railContainer) railContainer.appendChild(createCard(photo));
      if (sheetContainer) sheetContainer.appendChild(createCard(photo));
    });
  }

  function setupSceneExplorerEvents() {
    if (elements.sceneCloseBtn) {
      elements.sceneCloseBtn.addEventListener('click', closeSceneExplorer);
    }

    if (elements.sceneRetryBtn) {
      elements.sceneRetryBtn.addEventListener('click', () => {
        if (sceneState.activePhotoId) openSceneExplorer(sceneState.activePhotoId, true);
      });
    }
    if (elements.sceneErrorRetryBtn) {
      elements.sceneErrorRetryBtn.addEventListener('click', () => {
        if (sceneState.activePhotoId) openSceneExplorer(sceneState.activePhotoId, true);
      });
    }

    if (elements.sceneMaskToggle) {
      elements.sceneMaskToggle.addEventListener('click', () => {
        sceneState.showMasks = !sceneState.showMasks;
        elements.sceneMaskToggle.classList.toggle('active', sceneState.showMasks);
        elements.sceneMaskToggle.setAttribute('aria-pressed', String(sceneState.showMasks));
        if (sceneState.analysisData) renderSceneOverlays(sceneState.analysisData);
      });
    }

    if (elements.sceneLabelToggle) {
      elements.sceneLabelToggle.addEventListener('click', () => {
        sceneState.showLabels = !sceneState.showLabels;
        elements.sceneLabelToggle.classList.toggle('active', sceneState.showLabels);
        elements.sceneLabelToggle.setAttribute('aria-pressed', String(sceneState.showLabels));
        if (sceneState.analysisData) renderSceneOverlays(sceneState.analysisData);
      });
    }

    if (elements.sceneConfToggle) {
      elements.sceneConfToggle.addEventListener('click', () => {
        sceneState.showConf = !sceneState.showConf;
        elements.sceneConfToggle.classList.toggle('active', sceneState.showConf);
        elements.sceneConfToggle.setAttribute('aria-pressed', String(sceneState.showConf));
        if (sceneState.analysisData) renderSceneOverlays(sceneState.analysisData);
      });
    }

    if (elements.sheetToggleBtn) {
      elements.sheetToggleBtn.addEventListener('click', () => {
        if (elements.sceneResultsSheet) {
          elements.sceneResultsSheet.classList.toggle('collapsed');
          elements.sheetToggleBtn.textContent = elements.sceneResultsSheet.classList.contains('collapsed') ? '▲' : '▼';
        }
      });
    }
    if (elements.sheetDragHandle) {
      elements.sheetDragHandle.addEventListener('click', () => {
        if (elements.sceneResultsSheet) {
          elements.sceneResultsSheet.classList.toggle('collapsed');
          if (elements.sheetToggleBtn) {
            elements.sheetToggleBtn.textContent = elements.sceneResultsSheet.classList.contains('collapsed') ? '▲' : '▼';
          }
        }
      });
    }

    document.addEventListener('keydown', (e) => {
      if (!elements.sceneExplorerModal || elements.sceneExplorerModal.style.display === 'none') {
        return;
      }

      if (e.key === 'Escape') {
        e.preventDefault();
        closeSceneExplorer();
        return;
      }

      if (['ArrowDown', 'ArrowUp', 'ArrowLeft', 'ArrowRight'].includes(e.key)) {
        const cards = elements.railResultsList?.querySelectorAll('.rail-card');
        if (cards && cards.length) {
          const activeEl = document.activeElement;
          const currentIdx = Array.from(cards).indexOf(activeEl);
          let nextIdx = currentIdx;

          if (e.key === 'ArrowDown' || e.key === 'ArrowRight') {
            nextIdx = (currentIdx + 1) % cards.length;
          } else if (e.key === 'ArrowUp' || e.key === 'ArrowLeft') {
            nextIdx = currentIdx <= 0 ? cards.length - 1 : currentIdx - 1;
          }

          if (nextIdx >= 0 && cards[nextIdx]) {
            e.preventDefault();
            cards[nextIdx].focus();
          }
        }
      }
    });

    window.addEventListener('resize', () => {
      if (elements.sceneExplorerModal && elements.sceneExplorerModal.style.display !== 'none') {
        alignSceneSvgOverlay();
      }
    });
  }

  window.openSceneExplorer = openSceneExplorer;
  window.closeSceneExplorer = closeSceneExplorer;

  // --- Event Listeners Setup ---
  function setupEventListeners() {
    setupSceneExplorerEvents();
    // App Logo click -> Back to All Photos
    if (elements.appTitleGroup) {
      elements.appTitleGroup.style.cursor = 'pointer';
      if (elements.appTitleGroup) elements.appTitleGroup.addEventListener('click', () => {
        switchView('library');
      });
    }

    // Navigation Sidebar
    document.querySelectorAll('.nav-item').forEach(item => {
      item.addEventListener('click', () => {
        document.querySelectorAll('.nav-item').forEach(i => i.classList.remove('active'));
        item.classList.add('active');

        const view = item.dataset.view;
        switchView(view);
      });
    });

    // Pagination
    if (elements.prevPageBtn) elements.prevPageBtn.addEventListener('click', () => {
      if (state.page > 1) {
        state.page--;
        if (state.peopleQuery !== null) executePeopleSearch(state.page, state.peopleQuery, state.peopleOcrQuery || ''); else loadPhotos();
      }
    });

    if (elements.nextPageBtn) elements.nextPageBtn.addEventListener('click', () => {
      if (state.page < state.totalPages) {
        state.page++;
        if (state.peopleQuery !== null) executePeopleSearch(state.page, state.peopleQuery, state.peopleOcrQuery || ''); else loadPhotos();
      }
    });

    // Quick Search Input
    if (elements.quickSearchInput) elements.quickSearchInput.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') {
        if (state.view !== 'library') {
          switchView('library');
        }
        state.search = elements.quickSearchInput.value.trim();
        state.page = 1;
        loadPhotos();
      }
    });

    if (elements.quickSearchClear) elements.quickSearchClear.addEventListener('click', () => {
      elements.quickSearchInput.value = '';
      if (state.view !== 'library') {
        switchView('library');
      }
      state.search = '';
      state.page = 1;
      loadPhotos();
    });

    if (elements.clearSearchBtn) elements.clearSearchBtn.addEventListener('click', () => {
      state.search = '';
      state.tag = '';
      state.folder = '';
      state.hasNotes = null;
      elements.quickSearchInput.value = '';
      if (state.view !== 'library') {
        switchView('library');
      }
      if (elements.paginationBar) elements.paginationBar.style.display =  'flex';
      state.page = 1;
      loadPhotos();
    });

    // Folder selection (with view auto-switch)
    if (elements.foldersList) elements.foldersList.addEventListener('click', (e) => {
      const target = e.target.closest('.sub-item');
      if (!target) return;
      document.querySelectorAll('#foldersList .sub-item').forEach(i => i.classList.remove('active'));
      target.classList.add('active');
      document.querySelectorAll('#sidebarTagsList .tag-item').forEach(i => i.classList.remove('active'));

      if (state.view !== 'library') {
        switchView('library');
      }
      state.folder = target.dataset.folder || '';
      state.tag = '';
      state.search = '';
      state.hasNotes = null;
      state.page = 1;
      loadPhotos();
    });

    // Tag filter click (with view auto-switch)
    if (elements.sidebarTagsList) elements.sidebarTagsList.addEventListener('click', (e) => {
      const target = e.target.closest('.tag-item');
      if (!target) return;
      document.querySelectorAll('#sidebarTagsList .tag-item').forEach(i => i.classList.remove('active'));
      target.classList.add('active');
      document.querySelectorAll('#foldersList .sub-item').forEach(i => i.classList.remove('active'));

      if (state.view !== 'library') {
        switchView('library');
      }
      state.tag = target.dataset.tag || '';
      state.folder = '';
      state.search = '';
      state.hasNotes = null;
      state.page = 1;
      loadPhotos();
    });

    // Refresh button
    if (elements.refreshLibraryBtn) elements.refreshLibraryBtn.addEventListener('click', () => {
      if (state.view === 'indexing') {
        pollIndexingProgress();
      } else if (state.view === 'diagnostics') {
        loadDiagnostics();
      } else {
        checkStatus();
        loadFolders();
        loadTags();
        loadPhotos();
      }
    });

    // Warning Banner Dismiss Button
    if (elements.bannerDismissBtn) {
      if (elements.bannerDismissBtn) elements.bannerDismissBtn.addEventListener('click', () => {
        if (elements.driveWarningBanner) elements.driveWarningBanner.style.display =  'none';
      });
    }

    // Inspector toggle
    if (elements.toggleInspectorBtn) elements.toggleInspectorBtn.addEventListener('click', () => {
      elements.macInspector.classList.toggle('collapsed');
      elements.toggleInspectorBtn.classList.toggle('active');
      elements.toggleInspectorBtn.setAttribute('aria-expanded', String(!elements.macInspector.classList.contains('collapsed')));
    });

    if (elements.closeInspectorBtn) elements.closeInspectorBtn.addEventListener('click', () => {
      elements.macInspector.classList.add('collapsed');
      elements.toggleInspectorBtn.classList.remove('active');
      elements.toggleInspectorBtn.setAttribute('aria-expanded', 'false');
    });

    // Inspector image zoom
    if (elements.inspImg) elements.inspImg.addEventListener('click', () => {
      if (state.selectedId) {
        openLightbox(state.selectedId, elements.inspFilename.textContent);
      }
    });

    // Inspector Add Tag
    if (elements.inspAddTagBtn) elements.inspAddTagBtn.addEventListener('click', async () => {
      const newTag = elements.inspNewTagInput.value.trim();
      if (!newTag || !state.selectedId) return;

      const currentChips = Array.from(elements.inspTagChips.querySelectorAll('.tag-chip span:first-child'))
        .map(s => s.textContent.replace(/^#/, ''));
      if (!currentChips.includes(newTag)) {
        currentChips.push(newTag);
      }

      await api(`/api/photos/${state.selectedId}/tags`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ tags: currentChips }),
      });

      elements.inspNewTagInput.value = '';
      await loadTags();
      renderInspectorTags(currentChips, state.selectedId);
    });

    if (elements.inspNewTagInput) elements.inspNewTagInput.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') elements.inspAddTagBtn.click();
    });

    // Inspector Save Notes
    if (elements.saveNotesBtn) elements.saveNotesBtn.addEventListener('click', async () => {
      if (!state.selectedId) return;
      const notes = elements.inspNotesTextarea.value;
      await api(`/api/photos/${state.selectedId}/notes`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ notes }),
      });
      elements.notesSavedIndicator.classList.add('visible');
      setTimeout(() => elements.notesSavedIndicator.classList.remove('visible'), 2000);
    });

    // Analyze Scene (Scene Explorer)
    if (elements.inspAnalyzeSceneBtn) elements.inspAnalyzeSceneBtn.addEventListener('click', () => {
      if (!state.selectedId) return;
      openSceneExplorer(state.selectedId);
    });

    // Find Visually Similar (Semantic image-based query)
    if (elements.findSimilarSemanticBtn) elements.findSimilarSemanticBtn.addEventListener('click', () => {
      if (!state.selectedId) return;
      executeSemanticSearch(elements.inspFilename.textContent.replace(/\.[^/.]+$/, ''));
    });

    // Semantic Search Run
    if(elements.runSemanticSearchBtn) if (elements.runSemanticSearchBtn) elements.runSemanticSearchBtn.addEventListener('click', () => {
      executeSemanticSearch(elements.semanticQueryInput.value);
    });

    if (elements.semanticQueryInput) elements.semanticQueryInput.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') executeSemanticSearch(elements.semanticQueryInput.value);
    });

    document.querySelectorAll('.chip-suggestion').forEach(chip => {
      chip.addEventListener('click', () => {
        elements.semanticQueryInput.value = chip.dataset.query;
        executeSemanticSearch(chip.dataset.query);
      });
    });

    // Face Mode Tabs
    document.querySelectorAll('.mode-tab').forEach(tab => {
      tab.addEventListener('click', () => {
        document.querySelectorAll('.mode-tab').forEach(t => {
          t.classList.remove('active');
          t.setAttribute('aria-selected', 'false');
        });
        tab.classList.add('active');
        tab.setAttribute('aria-selected', 'true');

        const mode = tab.dataset.faceMode;
        state.faceSearchMode = mode;
        if (mode === 'library') {
          document.getElementById('faceLibraryPicker').style.display = 'block';
          document.getElementById('faceUploadPicker').style.display = 'none';
        } else {
          document.getElementById('faceLibraryPicker').style.display = 'none';
          document.getElementById('faceUploadPicker').style.display = 'block';
        }
      });
    });

    // Dropzone upload trigger
    if (elements.faceDropzone) elements.faceDropzone.addEventListener('click', () => elements.faceFileInput.click());
    if (elements.faceFileInput) elements.faceFileInput.addEventListener('change', (e) => {
      if (e.target.files.length) {
        const file = e.target.files[0];
        elements.faceFileNamePreview.textContent = `Selected: ${file.name} (${formatBytes(file.size)})`;
        elements.runFaceUploadBtn.disabled = false;
      }
    });

    if(elements.runFaceUploadBtn) if (elements.runFaceUploadBtn) elements.runFaceUploadBtn.addEventListener('click', async () => {
      const file = elements.faceFileInput.files[0];
      if (!file) return;

      const formData = new FormData();
      formData.append('file', file);
      formData.append('k', '100');

      if (elements.galleryEmptyState) elements.galleryEmptyState.style.display =  'none';
      elements.photoGrid.innerHTML = '<div class="empty-state"><p>Detecting face & searching library...</p></div>';

      try {
        const res = await fetch('/api/search/face-upload', {
          method: 'POST',
          body: formData,
        });
        if (!res.ok) {
          let msg = 'Face search failed';
          try {
            const err = await readJsonResponse(res);
            msg = err.detail || msg;
          } catch (_) {
            try {
              const txt = await res.text();
              if (txt) msg = txt;
            } catch (_) {}
          }
          throw new Error(msg);
        }
        const data = await readJsonResponse(res);
        elements.viewTitle.textContent = 'Uploaded Face Matches';
        elements.viewSubtitle.textContent = `${data.count} matches found`;
        renderPhotos(data.results);
      } catch (err) {
        showEmptyState('Face Upload Error', err.message);
      }
    });

    // Hybrid Beta Slider
    if (elements.hybridBetaSlider) elements.hybridBetaSlider.addEventListener('input', (e) => {
      const val = parseFloat(e.target.value);
      let desc = 'Balanced';
      if (val < 5) desc = 'Text Dominant';
      else if (val > 20) desc = 'Face Dominant';
      elements.betaValueLabel.textContent = `${val.toFixed(1)} (${desc})`;
    });

    // Hybrid Target Mode Switcher (Upload Targeted Photo vs Select from Library)
    if (elements.hybridModeUploadBtn && elements.hybridModeLibraryBtn) {
      if(elements.hybridModeUploadBtn) if (elements.hybridModeUploadBtn) elements.hybridModeUploadBtn.addEventListener('click', () => {
        elements.hybridModeUploadBtn.classList.add('active');
        elements.hybridModeLibraryBtn.classList.remove('active');
        if (elements.hybridUploadTargetSection) elements.hybridUploadTargetSection.style.display =  'block';
        if (elements.hybridLibraryTargetSection) elements.hybridLibraryTargetSection.style.display =  'none';
        state.hybridTargetMode = 'upload';
      });

      if(elements.hybridModeLibraryBtn) if (elements.hybridModeLibraryBtn) elements.hybridModeLibraryBtn.addEventListener('click', () => {
        elements.hybridModeLibraryBtn.classList.add('active');
        elements.hybridModeUploadBtn.classList.remove('active');
        if (elements.hybridUploadTargetSection) elements.hybridUploadTargetSection.style.display =  'none';
        if (elements.hybridLibraryTargetSection) elements.hybridLibraryTargetSection.style.display =  'block';
        state.hybridTargetMode = 'library';
      });
    }

    // Hybrid Target Dropzone & File Chooser
    if (elements.hybridDropzone && elements.hybridFaceFileInput) {
      if (elements.hybridDropzone) elements.hybridDropzone.addEventListener('click', (e) => {
        if (e.target.closest('#clearHybridUploadBtn')) return;
        elements.hybridFaceFileInput.click();
      });

      if(elements.hybridFaceFileInput) if (elements.hybridFaceFileInput) elements.hybridFaceFileInput.addEventListener('change', (e) => {
        if (e.target.files && e.target.files.length) {
          handleHybridTargetFile(e.target.files[0]);
        }
      });

      if (elements.hybridDropzone) elements.hybridDropzone.addEventListener('dragover', (e) => {
        e.preventDefault();
        elements.hybridDropzone.classList.add('dragover');
      });

      if (elements.hybridDropzone) elements.hybridDropzone.addEventListener('dragleave', (e) => {
        e.preventDefault();
        elements.hybridDropzone.classList.remove('dragover');
      });

      if (elements.hybridDropzone) elements.hybridDropzone.addEventListener('drop', (e) => {
        e.preventDefault();
        elements.hybridDropzone.classList.remove('dragover');
        if (e.dataTransfer.files && e.dataTransfer.files.length) {
          handleHybridTargetFile(e.dataTransfer.files[0]);
        }
      });
    }

    function handleHybridTargetFile(file) {
      if (!file.type.startsWith('image/')) {
        alert('Please select an image file (.jpg, .jpeg, .png, .webp, .bmp).');
        return;
      }
      state.hybridUploadedFile = file;
      elements.hybridUploadFileName.textContent = `${file.name} (${formatBytes(file.size)})`;
      elements.hybridUploadThumb.src = URL.createObjectURL(file);
      if (elements.hybridUploadPrompt) elements.hybridUploadPrompt.style.display =  'none';
      if (elements.hybridUploadPreview) elements.hybridUploadPreview.style.display =  'flex';
    }

    if (elements.clearHybridUploadBtn) {
      if(elements.clearHybridUploadBtn) if (elements.clearHybridUploadBtn) elements.clearHybridUploadBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        state.hybridUploadedFile = null;
        elements.hybridFaceFileInput.value = '';
        elements.hybridUploadThumb.src = '';
        if (elements.hybridUploadPrompt) elements.hybridUploadPrompt.style.display =  'flex';
        if (elements.hybridUploadPreview) elements.hybridUploadPreview.style.display =  'none';
      });
    }

    if (elements.pickHybridFaceBtn) elements.pickHybridFaceBtn.addEventListener('click', () => {
      if (state.selectedId) {
        elements.hybridSelectedFaceDisplay.textContent = state.hybridSelectedFace ? state.hybridSelectedFace.name : `Photo #${state.selectedId}`;
      } else {
        alert('Please select a photo in the grid first.');
      }
    });

    if(elements.runHybridSearchBtn) if (elements.runHybridSearchBtn) elements.runHybridSearchBtn.addEventListener('click', () => {
      executeHybridSearch(elements.hybridQueryInput.value, elements.hybridBetaSlider.value);
    });

    if (elements.hybridQueryInput) elements.hybridQueryInput.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') {
        elements.runHybridSearchBtn.click();
      }
    });

    // Face Library direct search button
    if (elements.searchSelectedFaceBtn) {
      if (elements.searchSelectedFaceBtn) elements.searchSelectedFaceBtn.addEventListener('click', () => {
        executePeopleSearch();
      });
    }

    // Indexing Start / Cancel
    if (elements.useDefaultFolderBtn) elements.useDefaultFolderBtn.addEventListener('click', () => {
      elements.indexFolderInput.value = '/run/media/neonjava/neonjava/MyMulMe';
    });

    if (elements.startIndexingBtn) elements.startIndexingBtn.addEventListener('click', async () => {
      const folder = elements.indexFolderInput.value.trim();
      const kind = document.querySelector('input[name="indexKind"]:checked').value;

      try {
        await api('/api/indexing/start', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ folder, kind }),
        });

        if (!state.indexingTimer) {
          state.indexingTimer = setInterval(pollIndexingProgress, 1000);
        }
        pollIndexingProgress();
      } catch (err) {
        alert(`Could not start indexing: ${err.message}`);
      }
    });

    if (elements.cancelIndexingBtn) elements.cancelIndexingBtn.addEventListener('click', async () => {
      await api('/api/indexing/cancel', { method: 'POST' });
    });

    if (elements.refreshDiagBtn) elements.refreshDiagBtn.addEventListener('click', loadDiagnostics);

    // Multi-select bulk tag
    if (elements.clearSelectionBtn) elements.clearSelectionBtn.addEventListener('click', () => {
      state.selectedIds.clear();
      updateMultiSelectUI();
    });

    if (elements.bulkTagBtn) elements.bulkTagBtn.addEventListener('click', () => {
      document.getElementById('bulkModalDesc').textContent = `Add tags to ${state.selectedIds.size} selected photos:`;
      elements.bulkTagsInput.value = '';
      elements.bulkTagModal.showModal();
    });

    if (elements.confirmBulkTagBtn) elements.confirmBulkTagBtn.addEventListener('click', async () => {
      const tags = elements.bulkTagsInput.value.split(',').map(t => t.trim()).filter(Boolean);
      if (!tags.length) return;

      await api('/api/photos/bulk-tags', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          photo_ids: Array.from(state.selectedIds),
          tags: tags,
        }),
      });

      elements.bulkTagModal.close();
      state.selectedIds.clear();
      updateMultiSelectUI();
      await loadTags();
      await loadPhotos();
    });

    // Slideshow Triggers & Controls
    if (elements.toolbarSlideshowBtn) {
      if (elements.toolbarSlideshowBtn) elements.toolbarSlideshowBtn.addEventListener('click', () => openSlideshow(0));
    }
    if (elements.startSlideshowBtn) {
      if (elements.startSlideshowBtn) elements.startSlideshowBtn.addEventListener('click', () => openSlideshow(0));
    }
    if (elements.closeSlideshowBtn) {
      if (elements.closeSlideshowBtn) elements.closeSlideshowBtn.addEventListener('click', closeSlideshow);
    }
    if (elements.slideshowPrevBtn) {
      if (elements.slideshowPrevBtn) elements.slideshowPrevBtn.addEventListener('click', prevSlide);
    }
    if (elements.slideshowNextBtn) {
      if (elements.slideshowNextBtn) elements.slideshowNextBtn.addEventListener('click', nextSlide);
    }
    if (elements.slideshowPlayPauseBtn) {
      if (elements.slideshowPlayPauseBtn) elements.slideshowPlayPauseBtn.addEventListener('click', toggleSlideshowPlay);
    }
    if (elements.slideshowFullscreenBtn) {
      if (elements.slideshowFullscreenBtn) elements.slideshowFullscreenBtn.addEventListener('click', toggleFullscreen);
    }
    if (elements.slideshowOverlay) {
      if (elements.slideshowOverlay) elements.slideshowOverlay.addEventListener('click', (e) => {
        if (e.target === elements.slideshowOverlay) closeSlideshow();
      });
    }

    // Slideshow Speed Selector Buttons
    document.querySelectorAll('.speed-btn').forEach(btn => {
      btn.addEventListener('click', () => {
        const speed = parseInt(btn.dataset.speed, 10) || 3500;
        setSlideshowSpeed(speed, btn);
      });
    });

    // Slideshow Keyboard Navigation
    document.addEventListener('keydown', (e) => {
      if (!state.slideshow.active) return;
      if (e.key === 'Escape') {
        closeSlideshow();
      } else if (e.key === 'ArrowRight' || e.key === 'PageDown') {
        nextSlide();
      } else if (e.key === 'ArrowLeft' || e.key === 'PageUp') {
        prevSlide();
      } else if (e.key === ' ') {
        e.preventDefault();
        toggleSlideshowPlay();
      } else if (e.key === 'f' || e.key === 'F') {
        toggleFullscreen();
      }
    });
  }

  // --- View Switcher ---
  function switchView(viewName) {
    state.peopleQuery = null;
    state.view = viewName;
    state.page = 1;
    if (state.indexingTimer) {
      clearInterval(state.indexingTimer);
      state.indexingTimer = null;
    }

    if (elements.searchControlsPanel) elements.searchControlsPanel.style.display =  'none';
    if (elements.semanticSearchForm) elements.semanticSearchForm.style.display =  'none';
    if (elements.faceSearchForm) elements.faceSearchForm.style.display =  'none';
    if (elements.multiSearchForm) elements.multiSearchForm.style.display =  'none';
    if (elements.indexingPanel) elements.indexingPanel.style.display =  'none';
    if (elements.diagnosticsPanel) elements.diagnosticsPanel.style.display =  'none';
    if (elements.userFindMePanel) if (elements.userFindMePanel) elements.userFindMePanel.style.display =  'none';
    if (elements.userPhotosPanel) if (elements.userPhotosPanel) elements.userPhotosPanel.style.display =  'none';
    if (elements.galleryView) elements.galleryView.style.display =  'block';
    if (elements.paginationBar) elements.paginationBar.style.display =  'flex';

    // Synchronize nav-item active highlight
    document.querySelectorAll('.nav-item').forEach(i => {
      if (i.dataset.view === viewName) {
        i.classList.add('active');
      } else {
        i.classList.remove('active');
      }
    });

    if (viewName === 'library') {
      state.tag = '';
      state.folder = '';
      state.search = '';
      state.hasNotes = null;
      document.querySelectorAll('#foldersList .sub-item').forEach(i => i.classList.remove('active'));
      document.querySelectorAll('#sidebarTagsList .tag-item').forEach(i => i.classList.remove('active'));
      const allFoldersBtn = document.querySelector('#foldersList .sub-item.all-folders');
      if (allFoldersBtn) allFoldersBtn.classList.add('active');
      if (elements.searchInfoBar) elements.searchInfoBar.style.display =  'none';
      loadPhotos();
    } else if (viewName === 'notes-filter') {
      state.hasNotes = true;
      loadPhotos();
    } else if (viewName === 'semantic') {
      if (elements.searchControlsPanel) elements.searchControlsPanel.style.display =  'block';
      if (elements.semanticSearchForm) elements.semanticSearchForm.style.display =  'block';
      elements.viewTitle.textContent = 'Semantic Search';
      elements.viewSubtitle.textContent = 'Natural language concept search';
      if (elements.semanticQueryInput) elements.semanticQueryInput.focus();
    } else if (viewName === 'face') {
      if (elements.searchControlsPanel) elements.searchControlsPanel.style.display =  'block';
      if (elements.faceSearchForm) elements.faceSearchForm.style.display =  'block';
      elements.viewTitle.textContent = 'Face Recognition Search';
      elements.viewSubtitle.textContent = 'Identity-based portrait search';
    } else if (viewName === 'multi') {
      if (elements.searchControlsPanel) elements.searchControlsPanel.style.display =  'block';
      if (elements.multiSearchForm) elements.multiSearchForm.style.display =  'block';
      elements.viewTitle.textContent = 'Hybrid Search';
      elements.viewSubtitle.textContent = 'Photo + Semantic face search';
      const semInput = document.getElementById('hybridSemanticQueryInput');
      if (semInput) semInput.focus();
    } else if (viewName === 'indexing') {
      if (elements.galleryView) elements.galleryView.style.display =  'none';
      if (elements.indexingPanel) elements.indexingPanel.style.display =  'block';
      if (elements.paginationBar) elements.paginationBar.style.display =  'none';
      elements.viewTitle.textContent = 'Indexing Engine';
      elements.viewSubtitle.textContent = 'Folder scanning & feature extraction';
      pollIndexingProgress();
    } else if (viewName === 'diagnostics') {
      if (elements.galleryView) elements.galleryView.style.display =  'none';
      if (elements.diagnosticsPanel) elements.diagnosticsPanel.style.display =  'block';
      if (elements.paginationBar) elements.paginationBar.style.display =  'none';
      elements.viewTitle.textContent = 'System Diagnostics';
      elements.viewSubtitle.textContent = 'Hardware, model, and database telemetry';
      loadDiagnostics();
    } else if (viewName === 'user-find-me') {
      if (elements.galleryView) elements.galleryView.style.display =  'none';
      if (elements.paginationBar) elements.paginationBar.style.display =  'none';
      if (elements.userFindMePanel) if (elements.userFindMePanel) elements.userFindMePanel.style.display =  'block';
      elements.viewTitle.textContent = 'Find My Photos';
      elements.viewSubtitle.textContent = 'Neural facial recognition matching';
    } else if (viewName === 'user-photos') {
      if (elements.galleryView) elements.galleryView.style.display =  'none';
      if (elements.paginationBar) elements.paginationBar.style.display =  'none';
      if (elements.userPhotosPanel) if (elements.userPhotosPanel) elements.userPhotosPanel.style.display =  'block';
      elements.viewTitle.textContent = 'My Uploaded Photos';
      elements.viewSubtitle.textContent = 'Personal photos collection';
      loadUserPhotos();
    }
  }

  // --- Helpers ---
  function escapeHtml(str) {
    if (!str) return '';
    return String(str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#039;');
  }

  function formatBytes(bytes) {
    if (!bytes || bytes <= 0) return '0 B';
    const units = ['B', 'KB', 'MB', 'GB', 'TB'];
    const i = Math.floor(Math.log(bytes) / Math.log(1024));
    return `${(bytes / Math.pow(1024, i)).toFixed(1)} ${units[i]}`;
  }

  // Launch when DOM is ready
  document.addEventListener('DOMContentLoaded', init);
})();

// Hybrid Search Logic (Photo + Semantic Search)
document.addEventListener("DOMContentLoaded", () => {
    const multiSearchForm = document.getElementById("multiSearchForm");
    if (!multiSearchForm) return;

    const multiModeUploadBtn = document.getElementById("multiModeUploadBtn");
    const multiModeLibraryBtn = document.getElementById("multiModeLibraryBtn");
    const multiUploadTargetSection = document.getElementById("multiUploadTargetSection");
    const multiLibraryTargetSection = document.getElementById("multiLibraryTargetSection");
    const multiFaceFileInput = document.getElementById("multiFaceFileInput");
    const multiUploadPreview = document.getElementById("multiUploadPreview");
    const multiUploadThumb = document.getElementById("multiUploadThumb");
    const multiUploadFileName = document.getElementById("multiUploadFileName");
    const clearMultiUploadBtn = document.getElementById("clearMultiUploadBtn");
    const hybridSemanticQueryInput = document.getElementById("hybridSemanticQueryInput");
    const runHybridSearchBtn = document.getElementById("runHybridSearchBtn");
    const cancelHybridSearchBtn = document.getElementById("cancelHybridSearchBtn");
    let activeSearchController = null;

    // Toggle between Upload person and Use selected photo
    if (multiModeUploadBtn && multiModeLibraryBtn) {
        multiModeUploadBtn.addEventListener('click', () => {
            multiModeUploadBtn.classList.add('active');
            multiModeLibraryBtn.classList.remove('active');
            multiModeUploadBtn.setAttribute('aria-selected', 'true');
            multiModeLibraryBtn.setAttribute('aria-selected', 'false');
            if (multiUploadTargetSection) multiUploadTargetSection.style.display = 'block';
            if (multiLibraryTargetSection) multiLibraryTargetSection.style.display = 'none';
        });

        multiModeLibraryBtn.addEventListener('click', () => {
            multiModeLibraryBtn.classList.add('active');
            multiModeUploadBtn.classList.remove('active');
            multiModeLibraryBtn.setAttribute('aria-selected', 'true');
            multiModeUploadBtn.setAttribute('aria-selected', 'false');
            if (multiLibraryTargetSection) multiLibraryTargetSection.style.display = 'flex';
            if (multiUploadTargetSection) multiUploadTargetSection.style.display = 'none';
            const selected = window.mymulmeSelectedPhotoId;
            const display = document.getElementById('multiSelectedFaceDisplay');
            if (!selected && display) display.textContent = 'Select a photo in the library';
            const meta = document.getElementById('multiSelectedFaceMeta');
            if (!selected && meta) meta.textContent = 'Click a gallery photo to use its primary face.';
        });
    }

    // Handle file selection
    if (multiFaceFileInput) {
        multiFaceFileInput.addEventListener('change', (e) => {
            if (e.target.files && e.target.files[0]) {
                const f = e.target.files[0];
                if (multiUploadFileName) multiUploadFileName.textContent = f.name;
                if (multiUploadThumb) multiUploadThumb.src = URL.createObjectURL(f);
                if (multiUploadPreview) multiUploadPreview.style.display = 'flex';
                const promptEl = document.getElementById('multiUploadPrompt');
                if (promptEl) promptEl.style.display = 'none';
            }
        });
    }

    // Clear uploaded face
    if (clearMultiUploadBtn) {
        clearMultiUploadBtn.addEventListener('click', () => {
            if (multiFaceFileInput) multiFaceFileInput.value = '';
            if (multiUploadPreview) multiUploadPreview.style.display = 'none';
            const promptEl = document.getElementById('multiUploadPrompt');
            if (promptEl) promptEl.style.display = 'block';
            if (multiUploadThumb) multiUploadThumb.src = '';
        });
    }

    // Run Hybrid Search
    if (runHybridSearchBtn) {
        runHybridSearchBtn.addEventListener('click', async () => {
            const formData = new FormData();
            const query = hybridSemanticQueryInput ? hybridSemanticQueryInput.value.trim() : '';
            const ocrQuery = document.getElementById('hybridOcrQueryInput')?.value.trim() || '';
            if (multiModeLibraryBtn?.classList.contains('active')) {
                await window.searchSelectedPeople(1, query, ocrQuery);
                return;
            }
            let hasFace = false;

            if (multiModeUploadBtn && multiModeUploadBtn.classList.contains('active') && multiFaceFileInput && multiFaceFileInput.files[0]) {
                formData.append("face_upload", multiFaceFileInput.files[0]);
                hasFace = true;
            } else if (multiModeLibraryBtn && multiModeLibraryBtn.classList.contains('active') && window.mymulmeSelectedPhotoId) {
                formData.append('face_photo_id', String(window.mymulmeSelectedPhotoId));
                hasFace = true;
            }

            if (query) {
                formData.append("query", query);
            }
            // Hybrid face searches should not silently stop at the small
            // default page size; the gallery can paginate the returned set.
            formData.append("k", "1000");

            if (!hasFace && !query) {
                if (hybridSemanticQueryInput) hybridSemanticQueryInput.focus();
                return;
            }

            try {
                activeSearchController?.abort();
                activeSearchController = new AbortController();
                runHybridSearchBtn.disabled = true;
                runHybridSearchBtn.textContent = 'Searching…';

                const resp = await fetch('/api/search/multi', {
                    method: 'POST',
                    body: formData,
                    signal: activeSearchController.signal
                });

                if (!resp.ok) {
                    const message = await resp.text();
                    throw new Error(message || `Search failed (${resp.status})`);
                }

                const data = await resp.json();
                if (!data || !Array.isArray(data.results)) {
                    throw new Error('The search service returned an invalid result. Please try again.');
                }
                let label = "Hybrid Search Results";
                if (hasFace && query) {
                    label = `Hybrid Search: Face + "${query}"`;
                } else if (query) {
                    label = `Semantic Search: "${query}"`;
                } else if (hasFace) {
                    label = "Face Search Results";
                }

                window.renderPhotos(data.results, label);

                const infoBar = document.getElementById("searchInfoBar");
                const infoText = document.getElementById("searchInfoText");
                if (infoBar) infoBar.style.display = "flex";
                if (infoText) {
                    if (hasFace && query) {
                        infoText.textContent = `Found ${data.results.length} photos of person matching "${query}"`;
                    } else if (query) {
                        infoText.textContent = `Found ${data.results.length} photos matching concept "${query}"`;
                    } else {
                        infoText.textContent = `Found ${data.results.length} photos of person`;
                    }
                }

            } catch (e) {
                if (e.name !== 'AbortError') {
                    console.error('Hybrid search error:', e);
                    const message = e instanceof Error ? e.message : 'Hybrid search failed.';
                    if (typeof showEmptyState === 'function') {
                        showEmptyState('Hybrid Search Error', message);
                    }
                }
            } finally {
                runHybridSearchBtn.disabled = false;
                runHybridSearchBtn.textContent = 'Find photos';
                activeSearchController = null;
            }
        });
    }

    // Cancel / Reset Hybrid Search
    if (cancelHybridSearchBtn) {
        cancelHybridSearchBtn.addEventListener('click', () => {
            activeSearchController?.abort();
            if (hybridSemanticQueryInput) hybridSemanticQueryInput.value = '';
            if (clearMultiUploadBtn) clearMultiUploadBtn.click();
        });
    }

    // Enter key triggers search
    if (hybridSemanticQueryInput) {
        hybridSemanticQueryInput.addEventListener('keydown', (e) => {
            if (e.key === 'Enter') {
                e.preventDefault();
                if (runHybridSearchBtn) runHybridSearchBtn.click();
            }
        });
    }
});

document.addEventListener('DOMContentLoaded', () => {
  const workspace = document.querySelector('.mac-workspace');
  const menuButton = document.getElementById('mobileMenuBtn');
  const backdrop = document.getElementById('sidebarBackdrop');
  const closeSidebar = () => {
    workspace?.classList.remove('sidebar-open');
    menuButton?.setAttribute('aria-expanded', 'false');
  };
  menuButton?.addEventListener('click', () => {
    const open = !workspace.classList.contains('sidebar-open');
    workspace.classList.toggle('sidebar-open', open);
    menuButton.setAttribute('aria-expanded', String(open));
  });
  backdrop?.addEventListener('click', closeSidebar);
  document.querySelectorAll('.nav-item').forEach((item) => item.addEventListener('click', () => {
    if (window.innerWidth <= 800) closeSidebar();
  }));
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') closeSidebar();
  });
});
