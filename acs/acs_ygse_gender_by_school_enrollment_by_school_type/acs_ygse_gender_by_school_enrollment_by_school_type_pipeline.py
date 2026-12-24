import os

import numpy as np
import pandas as pd

from bamboo_lib.connectors.models import Connector
from bamboo_lib.models import EasyPipeline, PipelineStep, Parameter
from bamboo_lib.steps import LoadStep

from acs.static import DICT_APIS, NULL_LIST
from acs.helper import create_geoid_in_df, select_geos, log_suppressed_districts
from acs.helper_2 import read_by_zone
from static import DICT_RENAME

api_key = os.environ['API_KEY']

class TransformStep(PipelineStep):
    def run_step(self, prev, params):
        year = params.get('year')
        estimate = params.get('estimate')
        # People not enrolled have no level or type of school: dim_1 = 7, dim_2 = 2
        # The Census API takes up to 50 variables per call: estimates and margins of error go apart
        apis = [
            DICT_APIS['acs_ygse_gender_by_school_enrollment_by_school_type_1'],
            DICT_APIS['acs_ygse_gender_by_school_enrollment_by_school_type_2']
        ]

        def transform_by_zone(year, geo, estimate, apis, api_key):
            df = read_by_zone(year, geo, estimate, apis, api_key)
            df = create_geoid_in_df(df, geo)
            df.set_index('geoid', inplace=True)
            df.rename(columns=DICT_RENAME, inplace=True)

            list_all = [
                [col for col in df.columns if col[0:3] == 'mea'],
                [col for col in df.columns if col[0:3] == 'moe']
            ]

            df_list = []

            for i in list_all:
                measure = i[0][0:3]
                df_type = df[i].transpose().reset_index()

                df_type[['measure1', 'dim']] = df_type['index'].str.split("-", expand=True)
                df_type[['dim_0', 'dim_1', 'dim_2']] = df_type['dim'].str.split("_", expand=True)

                df_type.drop(columns=['index', 'dim'], inplace=True)
                df_type.set_index(['dim_0', 'dim_1', 'dim_2'], inplace=True)
                df_type = df_type.transpose().unstack(level=0).reset_index()

                df_type.rename(columns={0: measure}, inplace=True)
                df_type = df_type[df_type['geoid'] != 'measure1']

                df_list.append(df_type)

            df_all = pd.merge(df_list[0], df_list[1], on=['dim_0', 'dim_1', 'dim_2', 'geoid'])
            df_all['year'] = year
            return df_all

        df_final = pd.DataFrame()
        list_geo = select_geos(params, ['us', 'state', 'county', 'place', 'public use microdata area', 'metropolitan statistical area/micropolitan statistical area', 'congressional district'] if estimate == '1' else ['us', 'state', 'county', 'place', 'public use microdata area', 'metropolitan statistical area/micropolitan statistical area', 'tract', 'congressional district'])

        for zone in list_geo:
            df_geo = transform_by_zone(year, zone, estimate, apis, api_key)
            df_final = df_final.append(df_geo).reset_index(drop=True)

        df_final[['dim_0', 'dim_1', 'dim_2']] = df_final[['dim_0', 'dim_1', 'dim_2']].astype(int)
        df_final[['mea', 'moe']] = df_final[['mea', 'moe']].astype(float)
        df_final.replace(NULL_LIST, np.nan, inplace=True)

        log_suppressed_districts(df_final, 'acs_ygse_gender_by_school_enrollment_by_school_type_{}'.format(estimate), params)

        return df_final

class AcsYgseGenderBySchoolEnrollmentBySchoolTypePipeline(EasyPipeline):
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
            'dim_0': 'UInt8',
            'dim_1': 'UInt8',
            'dim_2': 'UInt8',
            'geoid': 'String'
        }

        transform_step = TransformStep()

        load_step = LoadStep(
            "acs_ygse_gender_by_school_enrollment_by_school_type_{}".format(params.get('estimate')), db_connector, if_exists='append',
            dtype=dtype, pk=['geoid', 'year', 'dim_0', 'dim_1', 'dim_2'], nullable_list=['mea', 'moe']
        )

        return [transform_step, load_step]

if __name__ == '__main__':
    acs_pipeline = AcsYgseGenderBySchoolEnrollmentBySchoolTypePipeline()
    acs_pipeline.run({
        'year': '2024',
        'estimate': '5',
        'server': 'clickhouse-database',
        'geo': 'school_district'
    })
