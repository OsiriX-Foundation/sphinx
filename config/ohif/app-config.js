const dicomWebRoot = '/dcm4chee-arc/aets/DCM4CHEE/rs';

window.config = {
  routerBasename: null,
  showStudyList: true,
  showWarningMessageForCrossOrigin: true,
  showCPUFallbackMessage: true,
  showLoadingIndicator: true,
  strictZSpacingForVolumeViewport: true,
  extensions: [],
  modes: [],
  defaultDataSourceName: 'sphinx',
  dataSources: [
    {
      namespace: '@ohif/extension-default.dataSourcesModule.dicomweb',
      sourceName: 'sphinx',
      configuration: {
        friendlyName: 'SPHINX Archive',
        name: 'SPHINX Archive',
        qidoRoot: dicomWebRoot,
        wadoRoot: dicomWebRoot,
        qidoSupportsIncludeField: true,
        supportsWildcard: true,
        enableStudyLazyLoad: true,
        imageRendering: 'wadors',
        thumbnailRendering: 'thumbnail',
        thumbnailRequestStrategy: 'fetch',
        // Request the source codecs before the archive's raw-frame fallback.
        acceptHeader: [
          'multipart/related; type=image/jp2; transfer-syntax=1.2.840.10008.1.2.4.90',
          'multipart/related; type=image/jls; transfer-syntax=1.2.840.10008.1.2.4.80',
          'multipart/related; type=application/octet-stream; transfer-syntax=*',
        ],
        bulkDataURI: { enabled: true },
        omitQuotationForMultipartRequest: true,
        singlepart: 'pdf',
        dicomUploadEnabled: false,
        supportsReject: false,
      },
    },
  ],
};
