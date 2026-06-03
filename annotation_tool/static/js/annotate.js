/**
 * annotate.js — Annotation page logic (arboreal-zoomer)
 *
 * Data format: nodes with inline metrics, edges with description/subdescription,
 * central_node marking, no packages.
 */

(function ($) {
    'use strict';

    var state = {
        phase: 'sliders',
        bcThreshold: 0,
        callsThreshold: 0,
        selectedEntity: null,
        entityAnnotations: {},
        sampleId: null,
        centralNode: null,
        entityMetrics: {},
        graphData: null,
        allNodeIds: [],
        visibleNodeIds: [],
        lastSelectTime: null,
        sessionStartTime: null,
        phaseStartTime: null,
        bcValues: [],
        callsValues: [],
        zoomLevel: 1.0,
        minZoom: 0.25,
        maxZoom: 4.0,
        zoomStep: 1.25
    };

    // ── Logging ──────────────────────────────────────────────────────────

    var logBuffer = [];
    function logEvent(eventType, eventData) {
        logBuffer.push({
            sample_id: state.sampleId,
            timestamp: new Date().toISOString(),
            event_type: eventType,
            event_data: eventData || {}
        });
        if (logBuffer.length >= 20) flushLog();
    }

    function flushLog() {
        if (logBuffer.length === 0) return;
        var batch = logBuffer.splice(0);
        $.ajax({
            url: '/api/log_interactions', method: 'POST',
            contentType: 'application/json',
            data: JSON.stringify({ events: batch }),
            error: function () { logBuffer = batch.concat(logBuffer); }
        });
    }
    setInterval(flushLog, 5000);

    $(window).on('beforeunload', function () {
        logEvent('session_end', buildStateSnapshot());
        if (logBuffer.length > 0) {
            var payload = JSON.stringify({ events: logBuffer.splice(0) });
            if (navigator.sendBeacon)
                navigator.sendBeacon('/api/log_interactions',
                    new Blob([payload], { type: 'application/json' }));
        }
    });

    function buildStateSnapshot() {
        var elapsed = state.sessionStartTime ? (Date.now() - state.sessionStartTime) / 1000 : 0;
        return {
            phase: state.phase,
            bc_threshold: state.bcThreshold,
            calls_threshold: state.callsThreshold,
            visible_entities: state.visibleNodeIds.length,
            total_entities: state.allNodeIds.length,
            annotated_count: Object.keys(state.entityAnnotations).length,
            annotations: $.extend({}, state.entityAnnotations),
            session_duration_sec: Math.round(elapsed),
            notes_length: ($('#notes-input').val() || '').length
        };
    }

    // ── Init ─────────────────────────────────────────────────────────────

    function init() {
        state.sampleId = $('#annotation-data').data('sample-id');
        state.centralNode = $('#annotation-data').data('central-node');
        state.sessionStartTime = Date.now();
        state.phaseStartTime = Date.now();

        try { state.entityMetrics = JSON.parse($('#entity-metrics-json').text() || '{}'); }
        catch (e) { state.entityMetrics = {}; }
        try { state.graphData = JSON.parse($('#graph-data-json').text() || 'null'); }
        catch (e) { state.graphData = null; }

        state.allNodeIds = Object.keys(state.entityMetrics);

        try {
            var saved = JSON.parse($('#saved-annotations-json').text() || '{}');
            state.entityAnnotations = saved.entity_annotations || {};
            state.bcThreshold = (saved.slider_state && saved.slider_state.bc_threshold) || 0;
            state.callsThreshold = (saved.slider_state && saved.slider_state.calls_threshold) || 0;
        } catch (e) {}

        // Compute slider ranges from actual data - create discrete steps
        var bcValues = [], callsValues = [];
        $.each(state.entityMetrics, function (_, m) {
            if (bcValues.indexOf(m.bc) === -1) bcValues.push(m.bc);
            if (callsValues.indexOf(m.calls) === -1) callsValues.push(m.calls);
        });
        
        // Sort and add 0 as first value
        bcValues.sort(function(a, b) { return a - b; });
        callsValues.sort(function(a, b) { return a - b; });
        if (bcValues[0] !== 0) bcValues.unshift(0);
        if (callsValues[0] !== 0) callsValues.unshift(0);
        
        // Store sorted values for discrete slider
        state.bcValues = bcValues;
        state.callsValues = callsValues;
        
        // Find initial index positions
        var bcIndex = bcValues.indexOf(state.bcThreshold);
        var callsIndex = callsValues.indexOf(state.callsThreshold);
        if (bcIndex === -1) bcIndex = 0;
        if (callsIndex === -1) callsIndex = 0;

        $('#slider-bc').attr({ max: bcValues.length - 1, step: 1, min: 0 }).val(bcIndex);
        $('#slider-calls').attr({ max: callsValues.length - 1, step: 1, min: 0 }).val(callsIndex);
        $('#slider-bc-value').text(fmtMetric(state.bcThreshold));
        $('#slider-calls-value').text(fmtMetric(state.callsThreshold));

        updateVisibleEntities();
        buildProjectTree();
        updateZoomDisplay();  // Initialize zoom display
        bindEvents();

        logEvent('session_start', {
            total_entities: state.allNodeIds.length,
            central_node: state.centralNode,
            restored_annotations: Object.keys(state.entityAnnotations).length,
            viewport_width: window.innerWidth,
            viewport_height: window.innerHeight
        });

        renderDiagram();
    }

    function fmtMetric(v) {
        if (v === 0) return '0';
        if (v < 0.001) return v.toExponential(1);
        if (v < 1) return v.toFixed(4);
        return v.toFixed(1);
    }

    // ── Project tree (left panel) ───────────────────────────────────────

    function buildProjectTree() {
        var $tree = $('#project-tree').empty();
        var visible = {};
        for (var i = 0; i < state.visibleNodeIds.length; i++)
            visible[state.visibleNodeIds[i]] = true;

        // Build tree structure from node_id package paths
        var root = {};
        var nodes = (state.graphData && state.graphData.nodes) || [];
        var visCount = 0;

        for (var i = 0; i < nodes.length; i++) {
            var n = nodes[i];
            if (!visible[n.node_id]) continue;
            visCount++;

            var segments = n.node_id.split('.');
            var cur = root;
            // All segments except last are packages (directories)
            for (var s = 0; s < segments.length - 1; s++) {
                var seg = segments[s];
                if (!cur[seg]) cur[seg] = {};
                cur = cur[seg];
            }
            // Last segment is the class (leaf)
            var className = segments[segments.length - 1];
            cur[className] = n;  // store node object at leaf
        }

        // Render tree recursively, collapsing common prefixes
        renderTreeNode(root, $tree, 0);
        $('#entity-list-count').text(visCount);
    }

    function renderTreeNode(obj, $parent, depth) {
        var keys = Object.keys(obj).sort();
        for (var i = 0; i < keys.length; i++) {
            var key = keys[i];
            var val = obj[key];

            if (val && val.node_id) {
                // Leaf: a class/file node
                var ann = state.entityAnnotations[val.node_id];
                var hasCode = !!(val.code);
                var $item = $('<div class="tree-node file">')
                    .css('padding-left', (depth * 14 + 8) + 'px')
                    .attr('data-node-id', val.node_id)
                    .attr('title', val.node_id);
                if (ann) $item.addClass('tree-node-' + ann);

                // Use short name (last segment) for tree display
                var shortName = val.node_id.split('.').pop();
                var html = '<span class="tree-toggle">·</span>' +
                    '<span class="tree-icon">📄</span>' +
                    '<span class="tree-file-name">' + shortName + '</span>';
                if (ann)
                    html += '<span class="entity-ann-badge entity-ann-' + ann + '">' + ann + '</span>';
                if (hasCode)
                    html += '<span class="entity-code-badge" data-node-id="' + val.node_id + '">code</span>';
                $item.html(html);
                $parent.append($item);
            } else {
                // Directory: a package
                var $dir = $('<div class="tree-node dir">')
                    .css('padding-left', (depth * 14 + 8) + 'px');
                $dir.html('<span class="tree-toggle">▾</span>' +
                    '<span class="tree-icon">📁</span>' +
                    '<span>' + key + '</span>');
                $parent.append($dir);

                // Check if this directory has only one child directory (collapse)
                var childKeys = Object.keys(val);
                var onlyChildIsDir = childKeys.length === 1 && val[childKeys[0]] && !val[childKeys[0]].node_id;
                if (onlyChildIsDir) {
                    // Collapse: merge with child
                    var merged = {};
                    merged[key + '.' + childKeys[0]] = val[childKeys[0]];
                    $parent.children().last().remove();  // remove the dir we just added
                    renderTreeNode(merged, $parent, depth);
                } else {
                    renderTreeNode(val, $parent, depth + 1);
                }
            }
        }
    }

    // ── Mermaid builder ──────────────────────────────────────────────────

    function escM(s) {
        if (!s) return '';
        return s.replace(/"/g, '#quot;')
                .replace(/click/g, 'cli\u0441k')
                .replace(/constructor/g, 'constru\u0441tor')
                .replace(/toString/g, 't\u043eString')
                .replace(/</g, '&lt;').replace(/>/g, '&gt;');
    }

    // Extract just the method name from a full signature like
    // "public map(Tuple2< Integer, Integer > value)" → "map()"
    function simplifyMethod(sig) {
        var m = sig.match(/(\w+)\s*\(/);
        return m ? m[1] + '()' : sig;
    }

    function buildMermaidString(visibleSet) {
        if (!state.graphData) return '';
        var lines = ['flowchart TB'];
        var nodes = state.graphData.nodes || [];
        var edges = state.graphData.edges || [];
        var links = [];

        for (var i = 0; i < nodes.length; i++) {
            var n = nodes[i];
            if (!visibleSet[n.node_id]) continue;

            // Use short name for label, full id for node id (sanitized)
            var safeId = sanitizeId(n.node_id);
            // Extract short class name from node_id (last part after last dot)
            var shortName = n.node_id.split('.').pop();
            // Make class name bold and larger
            var parts = ['<b><span style="font-size:1.2em">' + escM(shortName) + '</span></b>'];
            if (n.methods && n.methods.length > 0) {
                var methods = n.methods.slice(0, 6);
                for (var mi = 0; mi < methods.length; mi++)
                    parts.push(escM(simplifyMethod(methods[mi])));
                if (n.methods.length > 6)
                    parts.push('... +' + (n.methods.length - 6) + ' more');
            }

            var cls = n.type === 'interface' ? 'entity' : 'baseClass';

            lines.push(safeId + '["' + parts.join('<hr/>') + '"]:::' + cls);
            links.push('click ' + safeId + ' href "javascript:markNode(\'' + n.node_id.replace(/'/g, "\\'") + '\', false)"');
        }

        for (var i = 0; i < edges.length; i++) {
            var e = edges[i];
            if (!visibleSet[e.node_id_from] || !visibleSet[e.node_id_to]) continue;
            var from = sanitizeId(e.node_id_from);
            var to = sanitizeId(e.node_id_to);
            var label = e.label || e.subdescription || '';
            var desc = e.description || '';
            var edgeLabel = label ? label : desc;
            
            // Different edge styles for different relationship types
            if (desc === 'Inheritance') {
                // Inheritance: dotted line with open arrow
                if (edgeLabel)
                    lines.push(from + ' ==> |"' + escM(edgeLabel) + '"| ' + to);
                else
                    lines.push(from + ' ==> ' + to);
            } else if (desc === 'Association') {
                // Association: solid line with regular arrow
                if (edgeLabel)
                    lines.push(from + ' --> |"' + escM(edgeLabel) + '"| ' + to);
                else
                    lines.push(from + ' --> ' + to);
            } else if (desc === 'Dependency') {
                // Dependency: dashed line
                if (edgeLabel)
                    lines.push(from + ' -.-> |"' + escM(edgeLabel) + '"| ' + to);
                else
                    lines.push(from + ' -.-> ' + to);
            } else {
                // Default: thick arrow
                if (edgeLabel)
                    lines.push(from + ' ==> |"' + escM(edgeLabel) + '"| ' + to);
                else
                    lines.push(from + ' ==> ' + to);
            }
        }

        for (var i = 0; i < links.length; i++) lines.push(links[i]);

        // Apply theme-appropriate colors
        var isDark = $('body').hasClass('dark');
        if (isDark) {
            lines.push('classDef baseClass fill:#16a34a,stroke:#4ade80,stroke-width:3px,color:#fff');
            lines.push('classDef entity fill:#8b5cf6,stroke:#a78bfa,stroke-width:3px,color:#fff');
        } else {
            lines.push('classDef baseClass fill:#dcfce7,stroke:#16a34a,stroke-width:3px,color:#000');
            lines.push('classDef entity fill:#e9d5ff,stroke:#8b5cf6,stroke-width:3px,color:#000');
        }
        return lines.join('\n');
    }

    // Sanitize node_id for MermaidJS (no dots, dollars, etc.)
    function sanitizeId(id) {
        return 'n_' + id.replace(/[^a-zA-Z0-9_]/g, '_');
    }

    // Reverse lookup: sanitized id → original node_id
    var _idMap = {};
    function buildIdMap() {
        _idMap = {};
        if (!state.graphData || !state.graphData.nodes) return;
        for (var i = 0; i < state.graphData.nodes.length; i++) {
            var n = state.graphData.nodes[i];
            _idMap[sanitizeId(n.node_id)] = n.node_id;
        }
    }

    // ── Diagram rendering ────────────────────────────────────────────────

    var renderSeq = 0;

    function renderDiagram() {
        if (typeof mermaid === 'undefined') { setTimeout(renderDiagram, 200); return; }

        buildIdMap();
        var visibleSet = {};
        for (var i = 0; i < state.visibleNodeIds.length; i++)
            visibleSet[state.visibleNodeIds[i]] = true;

        var code = buildMermaidString(visibleSet);
        if (!code || state.visibleNodeIds.length === 0) {
            $('#diagram-render').html('<div style="padding:40px;color:var(--text-muted);text-align:center;">No entities match current filter</div>');
            return;
        }

        mermaid.initialize({
            startOnLoad: false,
            theme: $('body').hasClass('dark') ? 'dark' : 'default',
            flowchart: { useMaxWidth: false, htmlLabels: true },
            securityLevel: 'loose'
        });

        var seq = ++renderSeq;
        var container = document.getElementById('diagram-render');

        mermaid.render('mermaid-graph-' + seq, code).then(function (result) {
            if (seq !== renderSeq) return;
            container.innerHTML = result.svg;
            if (result.bindFunctions) result.bindFunctions(container);
            fitSvgToContainer();
            applyAnnotationStyles();
            applyZoom();  // Apply current zoom level to new diagram
        }).catch(function (err) {
            console.warn('Mermaid render error:', err);
            container.innerHTML = '<div style="padding:20px;color:var(--danger);">Diagram render error. Try adjusting sliders.</div>';
        });
    }

    function fitSvgToContainer() {
        var $svg = $('#diagram-render svg').first();
        if (!$svg.length) return;
        var svg = $svg[0];
        var bbox = svg.getBBox();
        if (!bbox || bbox.width === 0) return;

        var pad = 20;
        var contentW = bbox.width + pad * 2;
        var contentH = bbox.height + pad * 2;

        // Set viewBox to content bounds
        svg.setAttribute('viewBox',
            (bbox.x - pad) + ' ' + (bbox.y - pad) + ' ' + contentW + ' ' + contentH);

        // Sizing heuristic: use natural pixel size of the content,
        // but shrink to fit if larger than the container.
        // This prevents 1–3 nodes from inflating to fill the whole panel.
        var $container = $('#diagram-render-area');
        var containerW = $container.width() || 800;
        var containerH = $container.height() || 600;

        var scaleW = containerW / contentW;
        var scaleH = containerH / contentH;
        var scale = Math.min(scaleW, scaleH);

        // Never enlarge beyond 1x the natural rendered size
        scale = Math.min(scale, 1.0);

        var displayW = Math.round(contentW * scale);
        var displayH = Math.round(contentH * scale);

        svg.setAttribute('width', displayW + 'px');
        svg.setAttribute('height', displayH + 'px');
        svg.style.maxWidth = containerW + 'px';
        svg.style.maxHeight = containerH + 'px';
        
        // Store original base dimensions for zoom to use
        $svg.data('original-width', displayW);
        $svg.data('original-height', displayH);
    }

    // ── Zoom ─────────────────────────────────────────────────────────────

    function applyZoom() {
        var $svg = $('#diagram-render svg').first();
        if (!$svg.length) {
            updateZoomDisplay();
            return;
        }
        
        // Get original dimensions set by fitSvgToContainer
        var origWidth = $svg.data('original-width');
        var origHeight = $svg.data('original-height');
        
        if (!origWidth || !origHeight) {
            // SVG not ready yet, just update display
            updateZoomDisplay();
            return;
        }
        
        // Calculate scaled dimensions
        var scaledWidth = origWidth * state.zoomLevel;
        var scaledHeight = origHeight * state.zoomLevel;
        
        // Remove max-width/max-height restrictions to allow zoom
        $svg.css({
            'max-width': 'none',
            'max-height': 'none'
        });
        
        // Apply new dimensions directly to SVG (no transform needed)
        $svg.attr('width', scaledWidth);
        $svg.attr('height', scaledHeight);
        
        updateZoomDisplay();
    }

    function updateZoomDisplay() {
        var percent = Math.round(state.zoomLevel * 100);
        $('#zoom-level-display').text(percent + '%');
    }

    function setZoom(level) {
        state.zoomLevel = Math.max(state.minZoom, Math.min(state.maxZoom, level));
        applyZoom();
        logEvent('zoom_change', { 
            zoom_level: state.zoomLevel, 
            zoom_percent: Math.round(state.zoomLevel * 100) 
        });
    }

    function zoomIn() {
        setZoom(state.zoomLevel * state.zoomStep);
    }

    function zoomOut() {
        setZoom(state.zoomLevel / state.zoomStep);
    }

    function resetZoom() {
        setZoom(1.0);
    }

    // ── Filtering ────────────────────────────────────────────────────────

    function updateVisibleEntities() {
        state.visibleNodeIds = [];
        $.each(state.entityMetrics, function (nodeId, m) {
            // Always include central node
            if (nodeId === state.centralNode) {
                state.visibleNodeIds.push(nodeId);
            } else if (m.bc >= state.bcThreshold && m.calls >= state.callsThreshold) {
                state.visibleNodeIds.push(nodeId);
            }
        });
        $('#entity-count').text(state.visibleNodeIds.length);
        $('#entity-total').text(state.allNodeIds.length);
        $('#btn-go-entity-edit').prop('disabled',
            !(state.phase === 'sliders' && state.visibleNodeIds.length > 0));
        updateAnnotationCounter();
    }

    function extractNodeId($node) {
        var id = $node.attr('id') || '';
        var match = id.match(/^flowchart-(.+?)-\d+$/);
        if (match && _idMap[match[1]]) return _idMap[match[1]];
        var dataId = $node.attr('data-id');
        if (dataId && _idMap[dataId]) return _idMap[dataId];
        if (_idMap[id]) return _idMap[id];
        return null;
    }

    function applyAnnotationStyles() {
        $('#diagram-render .node').each(function () {
            var $node = $(this);
            var nodeId = extractNodeId($node);
            if (!nodeId) return;
            $node.removeClass('node-required node-useful node-irrelevant node-selected');
            var ann = state.entityAnnotations[nodeId];
            if (ann) $node.addClass('node-' + ann);
            if (nodeId === state.selectedEntity) $node.addClass('node-selected');
        });
    }

    // ── Events ───────────────────────────────────────────────────────────

    var notesDebounce = null, scrollDebounce = null, resizeDebounce = null, renderDebounce = null;

    function scheduleRender() {
        clearTimeout(renderDebounce);
        renderDebounce = setTimeout(function () {
            renderDiagram();
            buildProjectTree();
        }, 300);
    }

    function bindEvents() {
        var sliderDebounce = null;
        function logSliderMove(source) {
            clearTimeout(sliderDebounce);
            sliderDebounce = setTimeout(function () {
                logEvent('slider_move', {
                    source: source, bc: state.bcThreshold,
                    calls: state.callsThreshold,
                    visible_entities: state.visibleNodeIds.length
                });
            }, 400);
        }

        $('#slider-bc').on('input', function () {
            var index = parseInt($(this).val());
            state.bcThreshold = state.bcValues[index] || 0;
            $('#slider-bc-value').text(fmtMetric(state.bcThreshold));
            updateVisibleEntities();
            scheduleRender();
            logSliderMove('bc');
        });

        $('#slider-calls').on('input', function () {
            var index = parseInt($(this).val());
            state.callsThreshold = state.callsValues[index] || 0;
            $('#slider-calls-value').text(fmtMetric(state.callsThreshold));
            updateVisibleEntities();
            scheduleRender();
            logSliderMove('calls');
        });

        $('#btn-go-entity-edit').on('click', enterEntityEditMode);
        $('#btn-back-sliders').on('click', enterSliderMode);

        $('#btn-save').on('click', function () { saveAnnotation('save'); });
        $('#btn-finalize').on('click', function () { saveAnnotation('finalize'); });

        $('#notes-input').on('input', function () {
            clearTimeout(notesDebounce);
            var len = $(this).val().length;
            notesDebounce = setTimeout(function () { logEvent('notes_edit', { length: len }); }, 1000);
        });

        $(document).on('visibilitychange', function () {
            logEvent('visibility_change', { hidden: document.hidden, phase: state.phase });
        });

        $('#diagram-render-area').on('scroll wheel', function () {
            clearTimeout(scrollDebounce);
            var $a = $('#diagram-render-area');
            scrollDebounce = setTimeout(function () {
                logEvent('diagram_scroll', { scroll_left: $a.scrollLeft(), scroll_top: $a.scrollTop() });
            }, 500);
        });

        $(window).on('resize', function () {
            clearTimeout(resizeDebounce);
            resizeDebounce = setTimeout(function () {
                fitSvgToContainer();
                logEvent('viewport_resize', { width: window.innerWidth, height: window.innerHeight });
            }, 500);
        });

        // Context menu buttons
        $('#node-context-menu .ctx-btn').on('click', function () {
            var label = $(this).data('label');
            if (label === 'clear') clearAnnotation();
            else annotateEntity(label);
            hideContextMenu();
        });

        $(document).on('mousedown', function (e) {
            if (!$(e.target).closest('#node-context-menu').length) hideContextMenu();
        });

        $(document).on('keydown', function (e) {
            if (e.key === 'Escape') {
                hideContextMenu();
                closeCodePopup();
            }
            
            // Zoom keyboard shortcuts
            if (e.ctrlKey || e.metaKey) {
                if (e.key === '+' || e.key === '=') {
                    e.preventDefault();
                    zoomIn();
                } else if (e.key === '-' || e.key === '_') {
                    e.preventDefault();
                    zoomOut();
                } else if (e.key === '0') {
                    e.preventDefault();
                    resetZoom();
                }
            }
        });

        // Entity list click → select entity for annotation
        $('#project-tree').on('click', '.tree-node.file[data-node-id]', function (e) {
            // Don't select entity if they clicked the code badge
            if ($(e.target).hasClass('entity-code-badge')) return;
            if (state.phase !== 'entity_edit') return;
            var nodeId = $(this).attr('data-node-id');
            if (nodeId) {
                var evt = window._lastMouseEvent || { pageX: 300, pageY: 300 };
                selectEntity(nodeId, evt.pageX, evt.pageY);
            }
        });

        // Code badge click → open code popup
        $('#project-tree').on('click', '.entity-code-badge', function (e) {
            e.stopPropagation();
            var nodeId = $(this).attr('data-node-id');
            openCodePopup(nodeId);
        });

        // Code popup close
        $('#code-popup-close').on('click', closeCodePopup);
        $('#code-popup').on('click', function (e) {
            if (e.target === this) closeCodePopup();
        });

        $(document).on('mousedown', function (e) { window._lastMouseEvent = e; });
        
        // Double-click on diagram nodes to open code viewer
        $(document).on('dblclick', '.node', function (e) {
            var $node = $(this);
            var nodeId = extractNodeId($node);
            if (nodeId) {
                e.preventDefault();
                e.stopPropagation();
                openCodePopup(nodeId);
            }
        });
        
        // Zoom button handlers
        $('#btn-zoom-in').on('click', zoomIn);
        $('#btn-zoom-out').on('click', zoomOut);
        $('#btn-zoom-reset').on('click', resetZoom);
        
        // Zoom with mouse wheel (Ctrl+Wheel)
        $('#diagram-render-area').on('wheel', function (e) {
            if (e.ctrlKey || e.metaKey) {
                e.preventDefault();
                if (e.originalEvent.deltaY < 0) {
                    zoomIn();
                } else {
                    zoomOut();
                }
            }
        });
    }

    // ── Context menu ─────────────────────────────────────────────────────

    function showContextMenu(nodeId, pageX, pageY) {
        state.selectedEntity = nodeId;
        var m = state.entityMetrics[nodeId] || {};
        $('#selected-entity-name').html('<span class="entity-name">' +
            (getNodeName(nodeId) || nodeId) + '</span>');
        $('#selected-entity-info').text(
            'bc:' + fmtMetric(m.bc || 0) + '  calls:' + fmtMetric(m.calls || 0));

        var ann = state.entityAnnotations[nodeId] || null;
        $('#node-context-menu .ctx-btn').removeClass('active');
        if (ann) {
            $('#node-context-menu .ctx-btn[data-label="' + ann + '"]').addClass('active');
            $('#node-context-menu .ctx-clear').show();
        } else {
            $('#node-context-menu .ctx-clear').hide();
        }

        var $menu = $('#node-context-menu');
        $menu.css({ left: pageX + 'px', top: pageY + 'px', display: 'flex' });
        var r = $menu[0].getBoundingClientRect();
        if (r.right > window.innerWidth) $menu.css('left', (pageX - r.width) + 'px');
        if (r.bottom > window.innerHeight) $menu.css('top', (pageY - r.height) + 'px');

        applyAnnotationStyles();
        buildProjectTree();
    }

    function hideContextMenu() { $('#node-context-menu').hide(); }

    // ── Code popup ───────────────────────────────────────────────────────

    function getNodeById(nodeId) {
        if (!state.graphData || !state.graphData.nodes) return null;
        for (var i = 0; i < state.graphData.nodes.length; i++) {
            if (state.graphData.nodes[i].node_id === nodeId)
                return state.graphData.nodes[i];
        }
        return null;
    }

    function openCodePopup(nodeId) {
        var node = getNodeById(nodeId);
        if (!node) return;
        var code = node.code || '';

        // Show full class name (node_id) in popup title
        $('#code-popup-title').text(nodeId);
        var $codeEl = $('#code-popup-content');

        if (!code) {
            $codeEl.text('(no source code available)');
            $codeEl.attr('class', '');
            $('#code-popup').css('display', 'flex');
            logEvent('file_view', { node_id: nodeId, has_code: false });
            return;
        }

        // Detect language — default to Java for now
        var lang = 'java';
        if (typeof hljs !== 'undefined') {
            try {
                var result = hljs.highlight(code, { language: lang });
                $codeEl.html(result.value);
                $codeEl.attr('class', 'hljs language-' + lang);
            } catch (e) {
                $codeEl.text(code);
                $codeEl.attr('class', '');
            }
        } else {
            $codeEl.text(code);
            $codeEl.attr('class', '');
        }

        $('#code-popup').css('display', 'flex');
        logEvent('file_view', { node_id: nodeId, has_code: true });
    }

    function closeCodePopup() {
        if ($('#code-popup').css('display') !== 'none') {
            $('#code-popup').css('display', 'none');
            logEvent('file_close', {});
        }
    }

    function getNodeName(nodeId) {
        var n = getNodeById(nodeId);
        if (!n) return null;
        // Return short name (last part after last dot)
        return nodeId.split('.').pop();
    }

    // ── Phases ───────────────────────────────────────────────────────────

    function enterEntityEditMode() {
        var t = (Date.now() - state.phaseStartTime) / 1000;
        state.phase = 'entity_edit';
        state.phaseStartTime = Date.now();
        $('#slider-bc, #slider-calls').prop('disabled', true);
        $('#btn-go-entity-edit').prop('disabled', true);
        $('#btn-back-sliders').show();
        $('#annotation-toolbar').show();
        $('#btn-save, #btn-finalize').prop('disabled', false);
        $('.diagram-hint').hide();
        $('#diagram-render-area').addClass('entity-edit-mode');
        $('#phase-badge').removeClass('phase-sliders').addClass('phase-entity').text('Entity Annotation');
        logEvent('phase_enter_entity_edit', {
            bc_threshold: state.bcThreshold, calls_threshold: state.callsThreshold,
            visible_entities: state.visibleNodeIds.length, time_in_slider_phase_sec: Math.round(t)
        });
    }

    function enterSliderMode() {
        var t = (Date.now() - state.phaseStartTime) / 1000;
        state.phase = 'sliders';
        state.selectedEntity = null;
        state.phaseStartTime = Date.now();
        $('#slider-bc, #slider-calls').prop('disabled', false);
        updateVisibleEntities();
        $('#btn-back-sliders').hide();
        $('#annotation-toolbar').hide();
        $('#btn-save, #btn-finalize').prop('disabled', true);
        $('.diagram-hint').show();
        $('#diagram-render-area').removeClass('entity-edit-mode');
        $('#phase-badge').removeClass('phase-entity').addClass('phase-sliders').text('Diagram Filtering');
        $('#selected-entity-name').text('Click an entity to annotate');
        $('#selected-entity-info').text('');
        hideContextMenu();
        renderDiagram();
        buildProjectTree();
        logEvent('phase_back_to_sliders', {
            time_in_entity_phase_sec: Math.round(t),
            annotated_count: Object.keys(state.entityAnnotations).length,
            annotations: $.extend({}, state.entityAnnotations)
        });
    }

    // ── Entity ops ───────────────────────────────────────────────────────

    function selectEntity(nodeId, pageX, pageY) {
        var dwellMs = state.lastSelectTime ? (Date.now() - state.lastSelectTime) : null;
        var prev = state.selectedEntity;
        state.lastSelectTime = Date.now();
        var m = state.entityMetrics[nodeId] || {};
        showContextMenu(nodeId, pageX, pageY);
        logEvent('entity_select', {
            entity: nodeId, entity_bc: m.bc, entity_calls: m.calls,
            current_annotation: state.entityAnnotations[nodeId] || null,
            previous_entity: prev, dwell_on_previous_ms: dwellMs
        });
    }

    function annotateEntity(label) {
        if (!state.selectedEntity) return;
        var prev = state.entityAnnotations[state.selectedEntity] || null;
        state.entityAnnotations[state.selectedEntity] = label;
        updateAnnotationCounter();
        applyAnnotationStyles();
        buildProjectTree();
        logEvent('entity_annotate', {
            entity: state.selectedEntity, label: label, previous: prev,
            annotated_count: Object.keys(state.entityAnnotations).length
        });
    }

    function clearAnnotation() {
        if (!state.selectedEntity) return;
        var prev = state.entityAnnotations[state.selectedEntity];
        if (!prev) return;
        delete state.entityAnnotations[state.selectedEntity];
        updateAnnotationCounter();
        applyAnnotationStyles();
        buildProjectTree();
        logEvent('entity_clear', {
            entity: state.selectedEntity, previous: prev,
            annotated_count: Object.keys(state.entityAnnotations).length
        });
    }

    function updateAnnotationCounter() {
        $('#annotation-count').text(Object.keys(state.entityAnnotations).length);
        $('#annotation-visible').text(state.visibleNodeIds.length);
    }

    // ── Save ─────────────────────────────────────────────────────────────

    function saveAnnotation(action) {
        logEvent(action, buildStateSnapshot());
        flushLog();
        $.ajax({
            url: window.location.pathname, method: 'POST',
            contentType: 'application/json',
            data: JSON.stringify({
                action: action,
                entity_annotations: state.entityAnnotations,
                slider_state: { bc_threshold: state.bcThreshold, calls_threshold: state.callsThreshold },
                notes: $('#notes-input').val() || ''
            }),
            success: function (r) { if (r.redirect) window.location.href = r.redirect; },
            error: function () { alert('Failed to save.'); }
        });
    }

    // ── markNode ─────────────────────────────────────────────────────────

    window.markNode = function (nodeId, forceCodeView) {
        if (state.visibleNodeIds.indexOf(nodeId) < 0) return;
        
        // If forceCodeView is true or if user double-clicked, open code viewer
        if (forceCodeView) {
            openCodePopup(nodeId);
            return;
        }
        
        // Otherwise, in entity_edit mode, show annotation context menu
        if (state.phase !== 'entity_edit') return;
        var evt = window._lastMouseEvent || { pageX: 300, pageY: 300 };
        selectEntity(nodeId, evt.pageX, evt.pageY);
    };

    $(document).ready(init);
})(jQuery);
