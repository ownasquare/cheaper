#!/usr/bin/env node
'use strict';

// Wrap the exact bytes of a model-list document in the signed envelope (spec 006, data-model.md 9).
// Used by the publish job (T025). Holds no key: the private half comes from the caller.
//
//   CHEAPER_CATALOG_SIGNING_KEY=<PEM> node cli/scripts/catalog/sign.js <document.json> <out.json> <kid>

const crypto = require('crypto');
const fs = require('fs');

function signEnvelope(payload, signers) {
  return JSON.stringify({
    envelope: 1,
    payload: Buffer.from(payload).toString('base64'),
    signatures: signers.map(({ kid, privateKey }) => {
      const key = crypto.createPrivateKey(privateKey);
      if (key.asymmetricKeyType !== 'rsa' || key.asymmetricKeyDetails.modulusLength !== 3072
          || key.asymmetricKeyDetails.publicExponent !== 65537n) {
        throw new Error('the signing key must be RSA 3072 with exponent 65537');
      }
      return { kid, alg: 'RS256',
        sig: crypto.sign('sha256', payload, { key, padding: crypto.constants.RSA_PKCS1_PADDING }).toString('base64') };
    }),
  }) + '\n';
}

if (require.main === module) {
  const [input, output, kid] = process.argv.slice(2);
  const privateKey = process.env.CHEAPER_CATALOG_SIGNING_KEY;
  if (!input || !output || !kid || !privateKey) {
    console.error('usage: CHEAPER_CATALOG_SIGNING_KEY=<PEM> sign.js <document.json> <out.json> <kid>');
    process.exit(2);
  }
  fs.writeFileSync(output, signEnvelope(fs.readFileSync(input), [{ kid, privateKey }]));
}

module.exports = { signEnvelope };
