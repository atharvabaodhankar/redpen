import httpx
import jwt
import respx

from redpen.github.auth import InstallationTokens, app_jwt


def test_app_jwt_claims(rsa_keypair):
    private_pem, public_pem = rsa_keypair
    token = app_jwt("1234", private_pem, now=1_700_000_000)
    claims = jwt.decode(token, public_pem, algorithms=["RS256"], options={"verify_exp": False})
    assert claims["iss"] == "1234"
    assert claims["exp"] - claims["iat"] <= 600


@respx.mock
async def test_installation_token_is_cached(rsa_keypair):
    route = respx.post("https://api.github.com/app/installations/7/access_tokens").mock(
        return_value=httpx.Response(201, json={"token": "ghs_abc"})
    )
    async with httpx.AsyncClient() as http:
        tokens = InstallationTokens("1234", rsa_keypair[0], "https://api.github.com", http)
        assert await tokens.get(7) == "ghs_abc"
        assert await tokens.get(7) == "ghs_abc"
    assert route.call_count == 1
