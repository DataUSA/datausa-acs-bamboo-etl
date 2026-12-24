import os

import numpy as np
import pandas as pd

from bamboo_lib.connectors.models import Connector
from bamboo_lib.models import EasyPipeline, PipelineStep, Parameter
from bamboo_lib.steps import LoadStep

from acs.static import DICT_APIS, NULL_LIST
from acs.helper import read_by_zone, create_geoid_in_df, select_geos, log_suppressed_districts

api_key = os.environ['API_KEY']

class TransformStep(PipelineStep):
    def run_step(self, prev, params):
        year = params.get('year')
        estimate = params.get('estimate')
        apis = DICT_APIS['acs_yg_median_gross_rent']

        def transform_by_zone(year, geo, estimate, apis, api_key):
            df = read_by_zone(year, geo, estimate, apis, api_key)
            df = create_geoid_in_df(df, geo)
            df.rename(columns={'B25064_001E': 'mea', 'B25064_001M': 'moe'}, inplace=True)
            df['year'] = year
            return df[['moe', 'mea', 'year', 'geoid']]

        df_final = pd.DataFrame()
        list_geo = select_geos(params, ['us', 'state', 'county', 'place', 'public use microdata area', 'metropolitan statistical area/micropolitan statistical area', 'congressional district'] if estimate == '1' else ['us', 'state', 'county', 'place', 'public use microdata area', 'metropolitan statistical area/micropolitan statistical area', 'tract', 'congressional district'])

        for zone in list_geo:
            df_geo = transform_by_zone(year, zone, estimate, apis, api_key)
            df_final = df_final.append(df_geo).reset_index(drop=True)

        df_final[['mea', 'moe']] = df_final[['mea', 'moe']].astype(float)
        df_final.replace(NULL_LIST, np.nan, inplace=True)

        log_suppressed_districts(df_final, 'acs_yg_median_gross_rent_{}'.format(estimate), params)

        return df_final

class AcsYgMedianGrossRentPipeline(EasyPipeline):
    @staticmethod
    def parameter_list():
        return [
            Parameter(label='year', name='year', dtype=str),
            Parameter(label='estimate', name='estimate', dtype=str),
            Parameter(label='server', name='server', dtype=str),
            Parameter(label='geo', name='geo', dtype=str)
        ]

    @staticmethod
    def steps(params):
        db_connector = Connector.fetch(params.get('server'), open('../../conns.yaml'))

        dtype = {
            'year': 'UInt16',
            'moe': 'Float32',
            'mea': 'Float32',
            'geoid': 'String'
        }

        transform_step = TransformStep()

        load_step = LoadStep(
            "acs_yg_median_gross_rent_{}".format(params.get('estimate')), db_connector, if_exists='append',
            dtype=dtype, pk=['geoid', 'year'], nullable_list=['mea', 'moe']
        )

        return [transform_step, load_step]

if __name__ == '__main__':
    acs_pipeline = AcsYgMedianGrossRentPipeline()
    acs_pipeline.run({
        'year': '2024',
        'estimate': '5',
        'server': 'clickhouse-database',
        'geo': 'school_district'
    })
